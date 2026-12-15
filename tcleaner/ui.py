"""Terminal UI: a live dashboard (progress + scrolling log) built on rich.

The UI is the single place that renders to the terminal. Logging handlers push
lines into it, so nothing ever prints over the live display.
"""

from __future__ import annotations

import time
from collections import deque
from typing import Deque

from rich.console import Console, Group, RenderableType
from rich.live import Live
from rich.panel import Panel
from rich.progress_bar import ProgressBar
from rich.table import Table
from rich.text import Text

_LEVEL_STYLE = {
    "DEBUG": "grey50",
    "INFO": "cyan",
    "SUCCESS": "green",
    "WARNING": "yellow",
    "ERROR": "red",
    "CRITICAL": "bold red",
}


def _shorten(text: str, width: int) -> str:
    text = " ".join(str(text).split())
    if width <= 1 or len(text) <= width:
        return text
    return text[: width - 1] + "…"


def _join(left: Text, right: Text, width: int) -> Text:
    """One line with ``left`` flush left and ``right`` flush right."""
    gap = width - len(left.plain) - len(right.plain)
    line = Text(no_wrap=True)
    line.append_text(left)
    line.append(" " * max(1, gap))
    line.append_text(right)
    return line


class UI:
    """Live progress bar + rolling log panel.

    When the output is not a real terminal the UI degrades to plain lines.
    """

    def __init__(
        self,
        console: Console,
        *,
        account: str = "",
        dry_run: bool = False,
        use_live: bool = True,
    ) -> None:
        self.console = console
        self.account = account
        self.dry_run = dry_run
        self.use_live = bool(use_live and console.is_terminal)

        self._live: Live | None = None
        self._logs: Deque[tuple[str, str, str]] = deque(maxlen=500)

        self.total = 0
        self.done = 0
        self.ok = 0
        self.failed = 0
        self.skipped = 0
        self.status = "idle"

    # ------------------------------------------------------------------ #
    # lifecycle
    # ------------------------------------------------------------------ #
    def start(self, status: str = "working") -> None:
        self.status = status
        if not self.use_live:
            return
        if self._live is None:
            self._live = Live(
                self._render,
                console=self.console,
                refresh_per_second=10,
                transient=False,
                get_renderable=self._render,
            )
            self._live.start(refresh=True)
        else:
            self._live.refresh()

    def stop(self) -> None:
        if self._live is not None:
            try:
                self._live.stop()
            finally:
                self._live = None

    def __enter__(self) -> "UI":
        self.start()
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.stop()

    # ------------------------------------------------------------------ #
    # state
    # ------------------------------------------------------------------ #
    def reset(self) -> None:
        self.total = 0
        self.done = 0
        self.ok = 0
        self.failed = 0
        self.skipped = 0
        self.status = "idle"

    def set_total(self, total: int) -> None:
        self.total = max(0, int(total))

    def set_status(self, status: str) -> None:
        self.status = _shorten(status, max(24, self.console.width - 46))

    def advance(self, outcome: str) -> None:
        self.done += 1
        if outcome == "done":
            self.ok += 1
        elif outcome == "failed":
            self.failed += 1
        else:
            self.skipped += 1

    # ------------------------------------------------------------------ #
    # logging
    # ------------------------------------------------------------------ #
    def push(self, level: str, message: str) -> None:
        level = (level or "INFO").upper()
        stamp = time.strftime("%H:%M:%S")
        self._logs.append((stamp, level, message))
        if not self.use_live:
            self._emit_plain(stamp, level, message)

    def _emit_plain(self, stamp: str, level: str, message: str) -> None:
        line = Text()
        line.append(f"{stamp} ", style="grey50")
        line.append(f"{level[:4]:<4} ", style=_LEVEL_STYLE.get(level, "white"))
        line.append(str(message), style="" if level == "INFO" else _LEVEL_STYLE.get(level, ""))
        self.console.print(line, soft_wrap=True, highlight=False)

    # ------------------------------------------------------------------ #
    # rendering
    # ------------------------------------------------------------------ #
    def _render(self) -> RenderableType:
        inner = max(40, self.console.width - 4)  # panel borders + horizontal padding

        title = Text(no_wrap=True)
        title.append(" Telegram Account Cleaner ", style="bold white on dark_cyan")
        if self.account:
            title.append(" ")
            title.append(_shorten(self.account, max(10, inner - 44)), style="bold")

        if self.dry_run:
            badge = Text(" DRY RUN ", style="bold black on yellow", no_wrap=True)
        else:
            badge = Text(" LIVE ", style="bold white on dark_red", no_wrap=True)
        head_line = _join(title, badge, inner)

        bar = ProgressBar(
            total=max(self.total, 1),
            completed=min(self.done, max(self.total, 1)),
            width=inner,
            pulse=self.total == 0,
            complete_style="cyan",
            finished_style="green",
        )

        stats = Text.assemble(
            ("ok ", "green"),
            (str(self.ok), "bold green"),
            ("  fail ", "red"),
            (str(self.failed), "bold red"),
            ("  skip ", "yellow"),
            (str(self.skipped), "bold yellow"),
            ("   "),
            (f"{self.done}/{self.total}" if self.total else str(self.done), "dim"),
        )

        status_width = max(12, inner - len(stats.plain) - 2)
        status = Text.assemble(("▶ ", "cyan"), (_shorten(self.status, status_width), "white"))
        status_line = _join(status, stats, inner)

        header_grid = Table.grid(expand=True)
        header_grid.add_column()
        header_grid.add_row(head_line)
        header_grid.add_row(bar)
        header_grid.add_row(status_line)

        header = Panel(
            header_grid,
            border_style="cyan",
            padding=(0, 1),
        )

        log_height = max(4, self.console.height - 10)
        log_panel = Panel(
            self._log_lines(log_height),
            title="[grey62]live log[/]",
            title_align="left",
            border_style="grey37",
            height=log_height + 2,
            padding=(0, 1),
        )

        return Group(header, log_panel)

    def _log_lines(self, height: int) -> RenderableType:
        entries = list(self._logs)[-height:]
        width = max(30, self.console.width - 18)
        lines: list[Text] = []

        for stamp, level, message in entries:
            style = _LEVEL_STYLE.get(level, "white")
            line = Text(no_wrap=True)
            line.append(f"{stamp} ", style="grey50")
            line.append(f"{level[:4]:<4} ", style=style)
            line.append(
                _shorten(message, width),
                style="" if level in {"INFO", "DEBUG"} else style,
            )
            lines.append(line)

        while len(lines) < height:
            lines.append(Text(""))

        return Group(*lines)
