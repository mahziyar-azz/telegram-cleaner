"""Telegram client creation and interactive login."""

from __future__ import annotations

import logging

from rich.prompt import Prompt
from telethon import TelegramClient, errors, types

from .config import Config
from .logging_setup import SUCCESS
from .ui import UI

log = logging.getLogger(__name__)


def display_name(entity: object) -> str:
    """Best effort human readable name for any Telegram entity."""
    title = getattr(entity, "title", None)
    if title:
        return str(title)
    parts = [getattr(entity, "first_name", None), getattr(entity, "last_name", None)]
    name = " ".join(str(part) for part in parts if part)
    if name:
        return name
    username = getattr(entity, "username", None)
    if username:
        return f"@{username}"
    return f"id:{getattr(entity, 'id', '?')}"


def build_client(config: Config) -> TelegramClient:
    """Create (but do not connect) the MTProto client."""
    config.session_dir.mkdir(parents=True, exist_ok=True)

    kwargs: dict[str, object] = {}
    proxy = config.proxy
    if proxy:
        kwargs["proxy"] = proxy
        log.debug("Using %s proxy %s:%s", config.proxy_type, config.proxy_host, config.proxy_port)

    return TelegramClient(
        str(config.session_path),
        config.api_id,
        config.api_hash,
        connection_retries=max(1, config.connection_retries),
        retry_delay=2,
        timeout=30,
        lang_code="en",
        **kwargs,
    )


async def ensure_authorized(client: TelegramClient, config: Config, ui: UI) -> types.User:
    """Connect and make sure the session is logged in. Returns the own user."""
    console = ui.console

    await client.connect()

    if await client.is_user_authorized():
        me = await client.get_me()
        log.log(SUCCESS, "Signed in as %s", _name(me))
        return me

    phone = config.phone
    if not phone:
        phone = Prompt.ask(
            "[bold]Phone number[/] [dim](international format, e.g. +989121234567)[/]",
            console=console,
        ).strip()
    if not phone:
        raise RuntimeError("A phone number is required to sign in.")

    sent = await _request_code(client, phone)

    signed_in = False
    for attempt in range(1, 4):
        code = Prompt.ask(
            f"[bold]Login code[/] [dim]({_code_target(sent.type)})[/]",
            console=console,
        ).strip()

        try:
            await client.sign_in(phone=phone, code=code, phone_code_hash=sent.phone_code_hash)
            signed_in = True
            break
        except errors.SessionPasswordNeededError:
            await _sign_in_2fa(client, config, ui)
            signed_in = True
            break
        except errors.PhoneCodeInvalidError:
            log.warning("Invalid login code (attempt %d/3)", attempt)
        except errors.PhoneCodeExpiredError:
            log.warning("Login code expired, requesting a new one")
            sent = await _request_code(client, phone)
        except errors.PhoneNumberInvalidError as exc:
            raise RuntimeError(f"Telegram rejected the phone number: {exc}") from exc

    if not signed_in:
        raise RuntimeError("Could not sign in after 3 attempts.")

    me = await client.get_me()
    log.log(SUCCESS, "Signed in as %s", _name(me))
    return me


# --------------------------------------------------------------------------- #
async def _request_code(client: TelegramClient, phone: str) -> types.auth.SentCode:
    try:
        sent = await client.send_code_request(phone)
    except errors.FloodWaitError as exc:
        raise RuntimeError(
            f"Telegram asks to wait {exc.seconds}s before requesting another code."
        ) from exc
    except errors.ApiIdInvalidError as exc:
        raise RuntimeError("API_ID / API_HASH are invalid - check my.telegram.org") from exc
    except errors.PhoneNumberInvalidError as exc:
        raise RuntimeError(f"Telegram rejected the phone number: {exc}") from exc

    log.info("Login code sent to your Telegram app (%s)", _code_target(sent.type))
    return sent


async def _sign_in_2fa(client: TelegramClient, config: Config, ui: UI) -> None:
    password = config.password
    for attempt in range(1, 4):
        if not password:
            password = Prompt.ask(
                "[bold]Two-factor password[/]", password=True, console=ui.console
            )
        try:
            await client.sign_in(password=password)
            return
        except errors.PasswordHashInvalidError:
            log.warning("Wrong two-factor password (attempt %d/3)", attempt)
            password = None
    raise RuntimeError("Could not verify the two-factor password.")


def _code_target(sent_type: object) -> str:
    if isinstance(sent_type, types.auth.SentCodeTypeApp):
        return "in-app notification"
    if isinstance(sent_type, types.auth.SentCodeTypeSms):
        return "SMS"
    if isinstance(sent_type, types.auth.SentCodeTypeCall):
        return "phone call"
    if isinstance(sent_type, types.auth.SentCodeTypeFlashCall):
        return "flash call"
    if isinstance(sent_type, types.auth.SentCodeTypeEmailCode):
        return "email"
    return "Telegram"


def _name(entity: object) -> str:
    name = display_name(entity)
    username = getattr(entity, "username", None)
    if username:
        return f"{name} (@{username})"
    return name
