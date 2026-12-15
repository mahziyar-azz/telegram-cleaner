"""Regenerate the terminal screenshot used in README.md (docs/dashboard.svg).

Run from the project root:  python tools/make_screenshot.py

It renders the dashboard with realistic sample data - no Telegram connection is
made, and nothing in your account is touched.
"""

from __future__ import annotations

import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from rich.console import Console  # noqa: E402

import main as app  # noqa: E402
from tcleaner.actions import DONE, FAILED, SKIPPED, Executor  # noqa: E402
from tcleaner.config import Config  # noqa: E402
from tcleaner.ui import UI  # noqa: E402

WIDTH = 100
HEIGHT = 22


def sample_config() -> Config:
    return Config(
        api_id=1,
        api_hash="x",
        phone=None,
        password=None,
        session_name="cleaner",
        session_dir=ROOT / "sessions",
        log_dir=ROOT / "logs",
        report_dir=ROOT / "reports",
        keep={"777000", "botfather", "spambot", "telegram", "saved messages"},
    )


def sample_executor(ui: UI) -> Executor:
    executor = Executor(None, sample_config(), ui)  # type: ignore[arg-type]
    executor.counts = Counter(
        {
            ("groups", DONE): 61,
            ("groups", SKIPPED): 2,
            ("channels", DONE): 38,
            ("channels", FAILED): 1,
            ("privates", DONE): 104,
            ("privates", SKIPPED): 1,
            ("bots", DONE): 22,
        }
    )
    executor.results = [
        {
            "status": FAILED,
            "title": "Crypto Signals VIP",
            "detail": "CHANNEL_PRIVATE",
        }
    ]
    executor.started_at = time.monotonic() - 268.4
    return executor


def main() -> None:
    console = Console(
        record=True,
        width=WIDTH,
        height=HEIGHT,
        force_terminal=True,
        color_system="truecolor",
    )

    ui = UI(console, account="Mahdi @mahdi · id 1234567", dry_run=False, use_live=True)
    ui.set_total(229)
    ui.done, ui.ok, ui.failed, ui.skipped = 229, 225, 1, 3
    ui.set_status("removing @stickers_bot")

    for level, message in (
        ("INFO", "Fetched 342 dialog(s)"),
        ("INFO", "Plan: 63 group(s), 39 channel(s), 105 private chat(s), 22 bot(s), 113 kept"),
        ("SUCCESS", "Left Old Crypto Signals"),
        ("SUCCESS", "Left Daily Deals 24/7"),
        ("WARNING", "Flood wait 34s on Big Meme Group - retry 1/3"),
        ("SUCCESS", "Left Big Meme Group"),
        ("SUCCESS", "Deleted Ali Rezaei"),
        ("SUCCESS", "Removed @stickers_bot"),
        ("INFO", "Finished: 225 done, 1 failed, 3 skipped in 268.4s"),
    ):
        ui.push(level, message)

    console.print(ui._render())

    app._print_summary(console, sample_executor(ui))
    console.print(
        "\n[dim]log[/]    logs/cleaner.log\n"
        "[dim]report[/] reports/report-20261215-220512.json"
    )

    out_dir = ROOT / "docs"
    out_dir.mkdir(exist_ok=True)
    svg_path = out_dir / "dashboard.svg"
    console.save_svg(str(svg_path), title="python main.py -a everything")
    print(f"wrote {svg_path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
