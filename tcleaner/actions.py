"""Executing the plan: leaving, deleting, blocking - with retries and stats."""

from __future__ import annotations

import asyncio
import logging
import random
import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable

from telethon import TelegramClient, errors, functions, types

from .config import Config
from .logging_setup import SUCCESS
from .planner import ACTION_ORDER, Item, Plan
from .telegram_client import display_name
from .ui import UI

log = logging.getLogger(__name__)

DONE = "done"
FAILED = "failed"
SKIPPED = "skipped"

# errors that mean "this chat is already in the desired state" -> not a failure
_SOFT_ERRORS = (
    errors.ChannelPrivateError,
    errors.ChatAdminRequiredError,
    errors.UserNotParticipantError,
    errors.UserAlreadyParticipantError,
    errors.UserPrivacyRestrictedError,
    errors.PeerIdInvalidError,
    errors.MessageDeleteForbiddenError,
    errors.ChatWriteForbiddenError,
)


@dataclass(slots=True)
class Outcome:
    status: str
    detail: str = ""


@dataclass
class Executor:
    client: TelegramClient
    config: Config
    ui: UI

    results: list[dict[str, Any]] = field(default_factory=list)
    counts: Counter = field(default_factory=Counter)
    started_at: float = field(default_factory=time.monotonic)

    # ------------------------------------------------------------------ #
    # public
    # ------------------------------------------------------------------ #
    async def run(self, plan: Plan, actions: set[str]) -> None:
        # action -> (handler, present participle, past tense, base verb)
        handlers: dict[str, tuple[Callable[[Item], Awaitable[None]], str, str, str]] = {
            "groups": (self.leave_group, "leaving", "left", "leave"),
            "channels": (self.leave_channel, "leaving", "left", "leave"),
            "privates": (self.delete_private, "deleting", "deleted", "delete"),
            "bots": (self.remove_bot, "removing", "removed", "remove"),
        }

        queue: list[tuple[str, Item, Callable[[Item], Awaitable[None]], str, str, str]] = []
        for action in ACTION_ORDER:
            if action not in actions:
                continue
            handler, present, past, base = handlers[action]
            for item in plan.items(action):
                queue.append((action, item, handler, present, past, base))

        self.ui.set_total(len(queue))
        self.started_at = time.monotonic()

        for index, (action, item, handler, present, past, base) in enumerate(queue, start=1):
            self.ui.set_status(f"{present} {item.label}")
            log.debug("(%d/%d) %s %s", index, len(queue), present, item.label)

            outcome = await self._run_one(item, handler, present, past, base)
            self._record(action, item, outcome)
            self.ui.advance(outcome.status)

        log.info(
            "Finished: %d done, %d failed, %d skipped in %.1fs",
            sum(v for (_, status), v in self.counts.items() if status == DONE),
            sum(v for (_, status), v in self.counts.items() if status == FAILED),
            sum(v for (_, status), v in self.counts.items() if status == SKIPPED),
            time.monotonic() - self.started_at,
        )

    def elapsed(self) -> float:
        return time.monotonic() - self.started_at

    def totals(self) -> dict[str, int]:
        totals = {DONE: 0, FAILED: 0, SKIPPED: 0}
        for (_, status), value in self.counts.items():
            totals[status] = totals.get(status, 0) + value
        return totals

    # ------------------------------------------------------------------ #
    # per item execution
    # ------------------------------------------------------------------ #
    async def _run_one(
        self,
        item: Item,
        handler: Callable[[Item], Awaitable[None]],
        present: str,
        past: str,
        base: str,
    ) -> Outcome:
        if self.config.dry_run:
            log.info("[dry-run] would %s %s", base, item.label)
            return Outcome(DONE, "dry-run")

        attempt = 0
        while True:
            try:
                await handler(item)
                log.log(SUCCESS, "%s %s", past.capitalize(), item.label)
                await self._pause()
                return Outcome(DONE)
            except (errors.FloodWaitError, errors.SlowModeWaitError) as exc:
                wait = int(getattr(exc, "seconds", 0)) + self.config.flood_extra_wait
                if attempt >= self.config.retries:
                    log.error("Giving up on %s (flood wait %ss)", item.label, wait)
                    return Outcome(FAILED, f"flood wait {wait}s")
                attempt += 1
                log.warning(
                    "Flood wait %ss on %s - retry %d/%d",
                    wait,
                    item.label,
                    attempt,
                    self.config.retries,
                )
                await asyncio.sleep(wait)
            except _SOFT_ERRORS as exc:
                name = type(exc).__name__
                log.warning("Skipped %s (%s)", item.label, name)
                return Outcome(SKIPPED, name)
            except errors.RPCError as exc:
                log.error("Failed %s: %s", item.label, _brief(exc))
                return Outcome(FAILED, _brief(exc))
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - one bad chat must not stop the run
                log.error("Failed %s: %s: %s", item.label, type(exc).__name__, _brief(exc))
                return Outcome(FAILED, f"{type(exc).__name__}: {_brief(exc)}")

    def _record(self, action: str, item: Item, outcome: Outcome) -> None:
        self.counts[(action, outcome.status)] += 1
        record = {
            "action": action,
            **item.as_dict(),
            "status": outcome.status,
            "detail": outcome.detail,
            "at": datetime.now(timezone.utc).isoformat(),
        }
        self.results.append(record)

    async def _pause(self) -> None:
        delay = self.config.delay
        if self.config.jitter:
            delay += random.uniform(0, self.config.jitter)
        if delay > 0:
            await asyncio.sleep(delay)

    # ------------------------------------------------------------------ #
    # handlers
    # ------------------------------------------------------------------ #
    async def leave_group(self, item: Item) -> None:
        entity = item.entity

        if self.config.purge_messages:
            await self._purge_own_messages(entity)

        if isinstance(entity, types.Chat):
            if getattr(entity, "deactivated", False):
                await self.client.delete_dialog(entity)
                return
            await self.client(
                functions.messages.DeleteChatUserRequest(
                    chat_id=entity.id, user_id=types.InputUserSelf()
                )
            )
            return

        await self.client(functions.channels.LeaveChannelRequest(channel=entity))

    async def leave_channel(self, item: Item) -> None:
        entity = item.entity

        if self.config.purge_messages:
            await self._purge_own_messages(entity)

        if getattr(entity, "creator", False) and self.config.delete_owned_channels:
            await self.client(functions.channels.DeleteChannelRequest(channel=entity))
            return

        await self.client(functions.channels.LeaveChannelRequest(channel=entity))

    async def delete_private(self, item: Item) -> None:
        entity = item.entity

        if self.config.private_mode == "clear":
            await self.client(
                functions.messages.DeleteHistoryRequest(peer=entity, max_id=0, revoke=True)
            )
        else:
            await self.client.delete_dialog(entity, revoke=True)

        if self.config.block_privates and not getattr(entity, "deleted", False):
            await self._block(entity)

    async def remove_bot(self, item: Item) -> None:
        entity = item.entity
        await self.client.delete_dialog(entity, revoke=True)
        if self.config.block_bots:
            await self._block(entity)

    # ------------------------------------------------------------------ #
    # helpers
    # ------------------------------------------------------------------ #
    async def _block(self, entity: Any) -> None:
        try:
            await self.client(functions.contacts.BlockRequest(id=entity))
        except errors.RPCError as exc:
            log.warning("Could not block %s: %s", display_name(entity), _brief(exc))

    async def _purge_own_messages(self, entity: Any) -> None:
        """Delete our own messages in a chat before leaving it."""
        limit = self.config.purge_limit or None
        batch: list[int] = []
        deleted = 0

        async for message in self.client.iter_messages(entity, from_user="me", limit=limit):
            batch.append(message.id)
            if len(batch) >= 100:
                deleted += await self._delete_batch(entity, batch)
                batch.clear()

        if batch:
            deleted += await self._delete_batch(entity, batch)

        if deleted:
            log.info("Purged %d own message(s) from %s", deleted, display_name(entity))

    async def _delete_batch(self, entity: Any, ids: list[int]) -> int:
        try:
            await self.client.delete_messages(entity, ids, revoke=True)
            return len(ids)
        except errors.FloodWaitError:
            raise
        except Exception as exc:  # noqa: BLE001
            log.warning("Purge batch failed in %s: %s", display_name(entity), _brief(exc))
            return 0


def _brief(exc: BaseException) -> str:
    text = str(exc) or type(exc).__name__
    return text if len(text) <= 140 else text[:137] + "…"
