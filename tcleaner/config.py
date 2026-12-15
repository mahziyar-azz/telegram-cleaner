"""Configuration loading, validation and CLI overrides.

Everything is driven by ``.env`` plus optional command line flags. Nothing here
talks to Telegram - it only produces a validated :class:`Config` object.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = PROJECT_ROOT / ".env"

# Chats that are never touched, on top of whatever the user adds in .env.
DEFAULT_KEEP: tuple[str, ...] = (
    "777000",  # Telegram service notifications
    "telegram",  # Telegram support chat
    "botfather",
    "spambot",
    "saved messages",
)

PRIVATE_MODES = ("delete", "clear")
PROXY_TYPES = ("socks5", "socks4", "http")


class ConfigError(RuntimeError):
    """Raised when the configuration is missing or invalid."""


# --------------------------------------------------------------------------- #
# env helpers
# --------------------------------------------------------------------------- #
def _env(name: str, default: str | None = None) -> str | None:
    raw = os.getenv(name)
    if raw is None:
        return default
    raw = raw.strip()
    return raw or default


def _env_bool(name: str, default: bool) -> bool:
    raw = _env(name)
    if raw is None:
        return default
    return raw.lower() in {"1", "true", "yes", "y", "on"}


def _env_int(name: str, default: int) -> int:
    raw = _env(name)
    if raw is None:
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} must be an integer, got {raw!r}") from exc


def _env_float(name: str, default: float) -> float:
    raw = _env(name)
    if raw is None:
        return default
    try:
        return float(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} must be a number, got {raw!r}") from exc


def parse_keep(raw: str | None) -> set[str]:
    """Turn ``"123, @user, My Group"`` into a normalized set of keep keys."""
    if not raw:
        return set()
    parts = raw.replace("\n", ",").split(",")
    return {part.strip().lower().lstrip("@") for part in parts if part.strip()}


def keep_keys(entity: Any) -> set[str]:
    """All identifiers an entity can be whitelisted by."""
    keys: set[str] = set()

    peer_id = getattr(entity, "id", None)
    if peer_id is not None:
        keys.add(str(peer_id).lower())

    username = getattr(entity, "username", None)
    if username:
        keys.add(username.lower())

    title = getattr(entity, "title", None)
    if not title:
        parts = [getattr(entity, "first_name", None), getattr(entity, "last_name", None)]
        title = " ".join(part for part in parts if part)
    if title:
        keys.add(" ".join(str(title).split()).lower())

    return keys


# --------------------------------------------------------------------------- #
# config object
# --------------------------------------------------------------------------- #
@dataclass(slots=True)
class Config:
    # credentials
    api_id: int
    api_hash: str
    phone: str | None
    password: str | None

    # paths
    session_name: str
    session_dir: Path
    log_dir: Path
    report_dir: Path

    # safety
    keep: set[str] = field(default_factory=set)
    keep_contacts: bool = True
    min_age_days: int = 0
    limit: int = 0

    # behaviour
    dry_run: bool = False
    delay: float = 1.5
    jitter: float = 0.7
    retries: int = 3
    flood_extra_wait: int = 5
    connection_retries: int = 5
    purge_messages: bool = False
    purge_limit: int = 0
    block_privates: bool = False
    block_bots: bool = True
    delete_owned_channels: bool = False
    private_mode: str = "delete"

    # proxy
    proxy_type: str = "socks5"
    proxy_host: str | None = None
    proxy_port: int | None = None
    proxy_user: str | None = None
    proxy_pass: str | None = None

    # ------------------------------------------------------------------ #
    @classmethod
    def from_env(cls) -> "Config":
        api_id_raw = _env("API_ID")
        api_hash = _env("API_HASH")

        if not api_id_raw or not api_hash:
            raise ConfigError(
                "API_ID and API_HASH are required.\n"
                f"  Copy {ENV_FILE.name}.example to {ENV_FILE.name} and fill them in\n"
                "  (create an app at https://my.telegram.org -> API development tools)."
            )
        try:
            api_id = int(api_id_raw)
        except ValueError as exc:
            raise ConfigError(f"API_ID must be a number, got {api_id_raw!r}") from exc

        private_mode = (_env("PRIVATE_MODE", "delete") or "delete").lower()
        if private_mode not in PRIVATE_MODES:
            raise ConfigError(
                f"PRIVATE_MODE must be one of {', '.join(PRIVATE_MODES)} - got {private_mode!r}"
            )

        proxy_type = (_env("PROXY_TYPE", "socks5") or "socks5").lower()
        if proxy_type not in PROXY_TYPES:
            raise ConfigError(
                f"PROXY_TYPE must be one of {', '.join(PROXY_TYPES)} - got {proxy_type!r}"
            )

        config = cls(
            api_id=api_id,
            api_hash=api_hash,
            phone=_env("PHONE"),
            password=_env("PASSWORD"),
            session_name=_env("SESSION_NAME", "cleaner") or "cleaner",
            session_dir=_path_env("SESSION_DIR", "sessions"),
            log_dir=_path_env("LOG_DIR", "logs"),
            report_dir=_path_env("REPORT_DIR", "reports"),
            keep=set(DEFAULT_KEEP) | parse_keep(_env("KEEP_CHATS")),
            keep_contacts=_env_bool("KEEP_CONTACTS", True),
            min_age_days=_env_int("MIN_AGE_DAYS", 0),
            limit=_env_int("LIMIT", 0),
            delay=_env_float("DELAY", 1.5),
            jitter=_env_float("JITTER", 0.7),
            retries=_env_int("RETRIES", 3),
            flood_extra_wait=_env_int("FLOOD_EXTRA_WAIT", 5),
            connection_retries=_env_int("CONNECTION_RETRIES", 5),
            purge_messages=_env_bool("PURGE_MESSAGES", False),
            purge_limit=_env_int("PURGE_LIMIT", 0),
            block_privates=_env_bool("BLOCK_PRIVATES", False),
            block_bots=_env_bool("BLOCK_BOTS", True),
            delete_owned_channels=_env_bool("DELETE_OWNED_CHANNELS", False),
            private_mode=private_mode,
            proxy_type=proxy_type,
            proxy_host=_env("PROXY_HOST"),
            proxy_port=_env_int("PROXY_PORT", 0) or None,
            proxy_user=_env("PROXY_USER"),
            proxy_pass=_env("PROXY_PASS"),
        )
        config.validate()
        return config

    # ------------------------------------------------------------------ #
    def validate(self) -> None:
        if self.delay < 0:
            raise ConfigError("DELAY cannot be negative")
        if self.jitter < 0:
            raise ConfigError("JITTER cannot be negative")
        if self.retries < 0:
            raise ConfigError("RETRIES cannot be negative")
        if self.min_age_days < 0:
            raise ConfigError("MIN_AGE_DAYS cannot be negative")
        if self.limit < 0:
            raise ConfigError("LIMIT cannot be negative")
        if self.purge_limit < 0:
            raise ConfigError("PURGE_LIMIT cannot be negative")
        if self.proxy_host and not self.proxy_port:
            raise ConfigError("PROXY_HOST is set but PROXY_PORT is missing")

    def ensure_dirs(self) -> None:
        for directory in (self.session_dir, self.log_dir, self.report_dir):
            directory.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------ #
    @property
    def session_path(self) -> Path:
        return self.session_dir / f"{self.session_name}.session"

    @property
    def log_path(self) -> Path:
        return self.log_dir / "cleaner.log"

    @property
    def proxy(self) -> dict[str, Any] | None:
        if not self.proxy_host or not self.proxy_port:
            return None
        proxy: dict[str, Any] = {
            "proxy_type": self.proxy_type,
            "addr": self.proxy_host,
            "port": self.proxy_port,
            "rdns": True,
        }
        if self.proxy_user:
            proxy["username"] = self.proxy_user
            proxy["password"] = self.proxy_pass or ""
        return proxy


def _path_env(name: str, default: str) -> Path:
    raw = _env(name, default) or default
    path = Path(raw).expanduser()
    return path if path.is_absolute() else PROJECT_ROOT / path


# --------------------------------------------------------------------------- #
# public entry point
# --------------------------------------------------------------------------- #
def load_config(args: Any) -> Config:
    """Build a :class:`Config` from ``.env`` + command line arguments."""
    if ENV_FILE.exists():
        load_dotenv(ENV_FILE, override=False)
    else:
        load_dotenv(override=False)  # still honour exported env vars

    config = Config.from_env()
    _apply_cli(config, args)
    config.ensure_dirs()
    return config


def _apply_cli(config: Config, args: Any) -> None:
    if getattr(args, "dry_run", False):
        config.dry_run = True
    if getattr(args, "keep", None):
        config.keep |= parse_keep(args.keep)
    if getattr(args, "session", None):
        config.session_name = args.session
    if getattr(args, "delay", None) is not None:
        config.delay = max(0.0, float(args.delay))
    if getattr(args, "older_than", None) is not None:
        config.min_age_days = max(0, int(args.older_than))
    if getattr(args, "limit", None) is not None:
        config.limit = max(0, int(args.limit))
    if getattr(args, "private_mode", None):
        config.private_mode = args.private_mode
    if getattr(args, "purge_messages", None) is not None:
        config.purge_messages = bool(args.purge_messages)
    if getattr(args, "keep_contacts", None) is not None:
        config.keep_contacts = bool(args.keep_contacts)
    if getattr(args, "block", None) is not None:
        config.block_privates = bool(args.block)
        config.block_bots = bool(args.block)
    config.validate()
