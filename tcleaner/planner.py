"""Scan dialogs and build an execution plan.

Nothing in this module changes the account - it only classifies what exists.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable

from telethon import TelegramClient, types

from .config import Config, keep_keys
from .telegram_client import display_name

log = logging.getLogger(__name__)

# item kinds (used for reporting)
KIND_GROUP_BASIC = "group_basic"
KIND_GROUP_SUPER = "group_super"
KIND_CHANNEL = "channel"
KIND_PRIVATE = "private"
KIND_BOT = "bot"

# actions (the user facing buckets)
ACTION_ORDER: tuple[str, ...] = ("groups", "channels", "privates", "bots")
ACTION_TITLES: dict[str, str] = {
    "groups": "Leave groups",
    "channels": "Leave channels",
    "privates": "Delete private chats",
    "bots": "Remove bots",
}
EVERYTHING: frozenset[str] = frozenset(ACTION_ORDER)


@dataclass(slots=True)
class Item:
    kind: str
    entity: Any
    title: str
    peer_id: int
    username: str | None = None
    last_activity: datetime | None = None

    @property
    def label(self) -> str:
        if self.username:
            return f"{self.title} (@{self.username})"
        return self.title

    def as_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "id": self.peer_id,
            "title": self.title,
            "username": self.username,
            "last_activity": self.last_activity.isoformat() if self.last_activity else None,
        }


@dataclass
class Plan:
    groups: list[Item] = field(default_factory=list)
    channels: list[Item] = field(default_factory=list)
    privates: list[Item] = field(default_factory=list)
    bots: list[Item] = field(default_factory=list)
    kept: list[tuple[str, str]] = field(default_factory=list)

    def items(self, action: str) -> list[Item]:
        return {
            "groups": self.groups,
            "channels": self.channels,
            "privates": self.privates,
            "bots": self.bots,
        }[action]

    def selected(self, actions: Iterable[str]) -> list[tuple[str, Item]]:
        chosen = set(actions)
        out: list[tuple[str, Item]] = []
        for action in ACTION_ORDER:
            if action in chosen:
                out.extend((action, item) for item in self.items(action))
        return out

    def count(self, actions: Iterable[str]) -> int:
        return len(self.selected(actions))

    def apply_limit(self, limit: int) -> None:
        if limit <= 0:
            return
        for action in ACTION_ORDER:
            items = self.items(action)
            if len(items) > limit:
                for dropped in items[limit:]:
                    self.kept.append((dropped.title, f"limit {limit} per category"))
                del items[limit:]


# --------------------------------------------------------------------------- #
async def fetch_dialogs(client: TelegramClient) -> list[Any]:
    """Fetch every dialog, archived ones included, without duplicates."""
    dialogs: dict[int, Any] = {}
    for archived in (False, True):
        async for dialog in client.iter_dialogs(archived=archived, ignore_migrated=True):
            dialogs[dialog.id] = dialog
    return list(dialogs.values())


def build_plan(dialogs: Iterable[Any], config: Config) -> Plan:
    plan = Plan()

    cutoff: datetime | None = None
    if config.min_age_days > 0:
        cutoff = datetime.now(timezone.utc) - timedelta(days=config.min_age_days)

    for dialog in dialogs:
        entity = getattr(dialog, "entity", None)
        if entity is None:
            continue

        title = display_name(entity)
        kind = classify(entity)

        if kind is None:
            plan.kept.append((title, "not a chat / saved messages"))
            continue
        if kind == "gone":
            plan.kept.append((title, "already left or kicked"))
            continue

        keys = keep_keys(entity)
        if keys & config.keep:
            plan.kept.append((title, "whitelisted"))
            continue

        if kind == KIND_PRIVATE and getattr(entity, "contact", False) and config.keep_contacts:
            plan.kept.append((title, "saved contact"))
            continue

        if kind == KIND_PRIVATE and getattr(entity, "support", False):
            plan.kept.append((title, "telegram support"))
            continue

        last_activity = _as_utc(getattr(dialog, "date", None))
        if cutoff and last_activity and last_activity > cutoff:
            plan.kept.append((title, f"active within {config.min_age_days} day(s)"))
            continue

        item = Item(
            kind=kind,
            entity=entity,
            title=title,
            peer_id=getattr(entity, "id", 0),
            username=getattr(entity, "username", None),
            last_activity=last_activity,
        )

        if kind in (KIND_GROUP_BASIC, KIND_GROUP_SUPER):
            plan.groups.append(item)
        elif kind == KIND_CHANNEL:
            plan.channels.append(item)
        elif kind == KIND_PRIVATE:
            plan.privates.append(item)
        elif kind == KIND_BOT:
            plan.bots.append(item)

    plan.apply_limit(config.limit)

    log.info(
        "Plan: %d group(s), %d channel(s), %d private chat(s), %d bot(s), %d kept",
        len(plan.groups),
        len(plan.channels),
        len(plan.privates),
        len(plan.bots),
        len(plan.kept),
    )
    return plan


def classify(entity: Any) -> str | None:
    """Map an entity to an item kind, ``"gone"`` or ``None``."""
    if isinstance(entity, types.User):
        if getattr(entity, "is_self", False):
            return None  # Saved Messages
        if getattr(entity, "bot", False):
            return KIND_BOT
        return KIND_PRIVATE

    if isinstance(entity, types.Chat):
        return KIND_GROUP_BASIC

    if isinstance(entity, types.Channel):
        if getattr(entity, "left", False) or getattr(entity, "kicked", False):
            return "gone"
        if getattr(entity, "megagroup", False) or getattr(entity, "gigagroup", False):
            return KIND_GROUP_SUPER
        return KIND_CHANNEL

    return None


def _as_utc(value: Any) -> datetime | None:
    if not isinstance(value, datetime):
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)
