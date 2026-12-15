"""Logging setup: rotating file log + live terminal log, one pipeline.

Both sinks receive the same records, so the terminal dashboard and
``logs/cleaner.log`` always agree.
"""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from typing import Any

from .config import Config

# a custom level between INFO and WARNING, for "this chat is done"
SUCCESS = 25
logging.addLevelName(SUCCESS, "SUCCESS")

LOG_FORMAT = "%(asctime)s | %(levelname)-8s | %(name)-22s | %(message)s"
DATE_FORMAT = "%Y-%m-%d %H:%M:%S"


class LiveHandler(logging.Handler):
    """Feeds records into the terminal dashboard (or plain console fallback)."""

    def __init__(self, ui: Any) -> None:
        super().__init__()
        self.ui = ui

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self.ui.push(record.levelname, record.getMessage())
        except Exception:  # pragma: no cover - never let logging kill the app
            self.handleError(record)


def setup_logging(config: Config, ui: Any, *, verbose: bool = False) -> logging.Logger:
    root = logging.getLogger()
    for handler in list(root.handlers):
        root.removeHandler(handler)
        try:
            handler.close()
        except Exception:
            pass

    root.setLevel(logging.DEBUG if verbose else logging.INFO)

    formatter = logging.Formatter(LOG_FORMAT, DATE_FORMAT)

    config.log_dir.mkdir(parents=True, exist_ok=True)
    file_handler = RotatingFileHandler(
        config.log_path,
        maxBytes=2_000_000,
        backupCount=3,
        encoding="utf-8",
    )
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(formatter)
    root.addHandler(file_handler)

    live_handler = LiveHandler(ui)
    live_handler.setLevel(logging.DEBUG if verbose else logging.INFO)
    live_handler.setFormatter(formatter)
    root.addHandler(live_handler)

    # keep the dashboard readable
    for noisy in (
        "telethon",
        "telethon.client.updates",
        "telethon.network.mtprotosender",
        "asyncio",
        "urllib3",
        "python_socks",
    ):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    logger = logging.getLogger("tcleaner")
    logger.debug("Logging initialised -> %s", config.log_path)
    return logger
