#!/usr/bin/env python3
"""Telegram Account Cleaner - entry point.

Leave groups, leave channels, delete private chats, remove bots - on your own
account, with a live terminal dashboard, whitelists and per-item error handling.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from datetime import datetime, timezone
from typing import Any

from rich.console import Console, Group
from rich.markup import escape
from rich.panel import Panel
from rich.prompt import Confirm, Prompt
from rich.table import Table
from rich.text import Text

from tcleaner import __version__
from tcleaner.actions import DONE, FAILED, SKIPPED, Executor
from tcleaner.config import Config, ConfigError, load_config
from tcleaner.logging_setup import setup_logging
from tcleaner.planner import (
    ACTION_ORDER,
    ACTION_TITLES,
    EVERYTHING,
    Plan,
    build_plan,
    fetch_dialogs,
)
from tcleaner.report import write_report
from tcleaner.telegram_client import build_client, ensure_authorized
from tcleaner.ui import UI

log = logging.getLogger("tcleaner")


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="telegram-cleaner",
        description="Clean your own Telegram account: leave groups/channels, "
        "delete private chats and bots.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "examples:\n"
            "  python main.py --stats                    # scan only, change nothing\n"
            "  python main.py -a everything --dry-run    # preview the whole cleanup\n"
            "  python main.py -a groups -a channels      # leave groups and channels\n"
            "  python main.py -a privates --older-than 30 --keep 'Mom,Work'\n"
        ),
    )
    parser.add_argument(
        "-a",
        "--action",
        action="append",
        choices=["groups", "channels", "privates", "bots", "everything"],
        help="what to clean (repeatable). Omit for the interactive menu.",
    )
    parser.add_argument(
        "--stats", action="store_true", help="only scan and print what would be cleaned"
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="log every action without performing it"
    )
    parser.add_argument("-y", "--yes", action="store_true", help="skip the confirmation prompt")
    parser.add_argument(
        "--limit", type=int, metavar="N", help="max items per category (safe test runs)"
    )
    parser.add_argument(
        "--older-than",
        type=int,
        metavar="DAYS",
        help="only touch chats whose last message is older than DAYS",
    )
    parser.add_argument(
        "--keep",
        metavar="LIST",
        help="extra whitelist: comma separated ids, @usernames or exact titles",
    )
    parser.add_argument(
        "--private-mode",
        choices=["delete", "clear"],
        help="delete the private dialog, or only wipe its history",
    )
    parser.add_argument(
        "--purge-messages",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="delete your own messages in a group/channel before leaving it",
    )
    parser.add_argument(
        "--keep-contacts",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="never delete 1:1 chats with people saved in your contacts",
    )
    parser.add_argument(
        "--block",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="block private chats / bots after removing them",
    )
    parser.add_argument(
        "--delay", type=float, metavar="SEC", help="pause between two actions"
    )
    parser.add_argument("--session", metavar="NAME", help="session file name")
    parser.add_argument("--no-live", action="store_true", help="plain log output, no dashboard")
    parser.add_argument("-v", "--verbose", action="store_true", help="debug logging")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


# --------------------------------------------------------------------------- #
# presentation helpers
# --------------------------------------------------------------------------- #
def _print_banner(console: Console) -> None:
    body = Group(
        Text.assemble(("Telegram Account Cleaner", "bold cyan"), (f"   v{__version__}", "dim")),
        Text(
            "Leave groups, leave channels, delete private chats, remove bots.",
            style="white",
        ),
        Text(""),
        Text.assemble(
            ("! ", "bold yellow"),
            (
                "This is a userbot: it acts as you. Automating an account can break "
                "Telegram's ToS - use it on your own account and at your own risk.",
                "yellow",
            ),
        ),
    )
    console.print(Panel(body, border_style="cyan", padding=(0, 2)))


def _print_settings(console: Console, config: Config) -> None:
    grid = Table.grid(padding=(0, 2))
    grid.add_column(style="dim", justify="right")
    grid.add_column()

    grid.add_row("mode", "[bold black on yellow] DRY RUN [/]" if config.dry_run else "[bold white on dark_red] LIVE [/]")
    grid.add_row("session", escape(str(config.session_path)))
    grid.add_row(
        "private chats",
        f"{config.private_mode}"
        + (" + block" if config.block_privates else "")
        + ("" if config.keep_contacts else " (contacts included)"),
    )
    grid.add_row("bots", "delete" + (" + block" if config.block_bots else ""))
    grid.add_row("purge own messages", "yes" if config.purge_messages else "no")
    grid.add_row("age filter", f"older than {config.min_age_days}d" if config.min_age_days else "none")
    grid.add_row("delay", f"{config.delay}s (+{config.jitter}s jitter)")
    grid.add_row("whitelist", f"{len(config.keep)} entries")
    if config.proxy_host:
        grid.add_row("proxy", f"{config.proxy_type}://{config.proxy_host}:{config.proxy_port}")
    if config.limit:
        grid.add_row("limit", f"{config.limit} per category")

    console.print(Panel(grid, title="[dim]settings[/]", title_align="left", border_style="grey37", padding=(0, 1)))


def _print_plan(console: Console, plan: Plan) -> None:
    table = Table(
        title="Scan result",
        title_style="bold white",
        header_style="bold cyan",
        border_style="grey37",
        expand=False,
    )
    table.add_column("Action", style="bold")
    table.add_column("Count", justify="right")
    table.add_column("Examples", overflow="fold", max_width=64)

    for action in ACTION_ORDER:
        items = plan.items(action)
        examples = ", ".join(item.title for item in items[:4])
        if len(items) > 4:
            examples += f", … (+{len(items) - 4})"
        table.add_row(
            ACTION_TITLES[action],
            f"[bold]{len(items)}[/]" if items else "[dim]0[/]",
            escape(examples) if examples else "[dim]—[/]",
        )

    table.add_row(
        "[bold]Everything[/]",
        f"[bold]{plan.count(EVERYTHING)}[/]",
        "[dim]all of the above[/]",
    )
    console.print(table)

    if plan.kept:
        kept = Table(
            title="Kept / skipped",
            title_style="dim",
            header_style="dim",
            border_style="grey30",
            show_edge=True,
            expand=False,
        )
        kept.add_column("Chat", overflow="fold", max_width=46)
        kept.add_column("Reason", style="dim")
        for title, reason in plan.kept[:15]:
            kept.add_row(escape(title), escape(reason))
        if len(plan.kept) > 15:
            kept.add_row(f"[dim]… {len(plan.kept) - 15} more[/]", "")
        console.print(kept)


def _print_summary(console: Console, executor: Executor) -> None:
    table = Table(
        title=f"Results  ({executor.elapsed():.1f}s)",
        title_style="bold white",
        header_style="bold cyan",
        border_style="grey37",
    )
    table.add_column("Action", style="bold")
    table.add_column(DONE.capitalize(), justify="right", style="green")
    table.add_column(FAILED.capitalize(), justify="right", style="red")
    table.add_column(SKIPPED.capitalize(), justify="right", style="yellow")

    for action in ACTION_ORDER:
        done = executor.counts[(action, DONE)]
        failed = executor.counts[(action, FAILED)]
        skipped = executor.counts[(action, SKIPPED)]
        if done or failed or skipped:
            table.add_row(ACTION_TITLES[action], str(done), str(failed), str(skipped))

    totals = executor.totals()
    table.add_section()
    table.add_row(
        "[bold]Total[/]",
        f"[bold green]{totals[DONE]}[/]",
        f"[bold red]{totals[FAILED]}[/]",
        f"[bold yellow]{totals[SKIPPED]}[/]",
    )
    console.print(table)

    failures = [record for record in executor.results if record["status"] == FAILED]
    if failures:
        console.print("\n[bold red]Failures:[/]")
        for record in failures[:10]:
            console.print(
                f"  [red]x[/] {escape(record['title'])} [dim]— {escape(str(record['detail']))}[/]"
            )
        if len(failures) > 10:
            console.print(f"  [dim]… {len(failures) - 10} more (see the report)[/]")


def _resolve_actions(args: argparse.Namespace, plan: Plan, console: Console) -> set[str]:
    chosen: set[str] = set()
    for raw in args.action or []:
        value = raw.lower()
        if value in {"everything", "all"}:
            chosen |= set(EVERYTHING)
        elif value in EVERYTHING:
            chosen.add(value)
    if chosen:
        return chosen

    console.print()
    console.print("[bold]What do you want to clean?[/]")
    for index, action in enumerate(ACTION_ORDER, start=1):
        console.print(
            f"  [bold cyan]{index}[/]) {ACTION_TITLES[action]} [dim]({len(plan.items(action))})[/]"
        )
    console.print(f"  [bold cyan]5[/]) Everything [dim]({plan.count(EVERYTHING)})[/]")

    raw = Prompt.ask(
        "Select [dim](numbers, comma separated)[/]", default="5", console=console
    )

    result: set[str] = set()
    for token in raw.replace(" ", "").split(","):
        if not token:
            continue
        if token in {"5", "a", "all", "everything"}:
            result |= set(EVERYTHING)
        elif token in {"1", "2", "3", "4"}:
            result.add(ACTION_ORDER[int(token) - 1])
        else:
            console.print(f"[yellow]Ignoring unknown choice:[/] {escape(token)}")
    return result


def _account_label(me: Any) -> str:
    name = " ".join(part for part in (me.first_name, me.last_name) if part) or "account"
    handle = f" @{me.username}" if me.username else ""
    return f"{name}{handle} · id {me.id}"


# --------------------------------------------------------------------------- #
# main flow
# --------------------------------------------------------------------------- #
async def run(args: argparse.Namespace) -> int:
    console = Console()

    try:
        config = load_config(args)
    except ConfigError as exc:
        console.print(Panel(escape(str(exc)), title="[bold red]Configuration error[/]", border_style="red"))
        return 2

    ui = UI(console, dry_run=config.dry_run, use_live=not args.no_live)
    setup_logging(config, ui, verbose=args.verbose)

    _print_banner(console)
    _print_settings(console, config)

    client = build_client(config)
    try:
        try:
            me = await ensure_authorized(client, config, ui)
        except Exception as exc:  # noqa: BLE001 - login problems are user facing
            log.error("Login failed: %s", exc)
            console.print(f"\n[bold red]Login failed:[/] {escape(str(exc))}")
            return 3

        ui.account = _account_label(me)

        ui.set_total(0)
        ui.start("fetching dialogs…")
        try:
            dialogs = await fetch_dialogs(client)
        finally:
            ui.stop()
        log.info("Fetched %d dialog(s)", len(dialogs))

        plan = build_plan(dialogs, config)
        _print_plan(console, plan)

        if args.stats:
            console.print("[dim]Scan only - nothing was changed.[/]")
            return 0

        actions = _resolve_actions(args, plan, console)
        if not actions:
            console.print("[yellow]Nothing selected - exiting.[/]")
            return 0

        total = plan.count(actions)
        if total == 0:
            console.print("[yellow]Nothing to do for the selected action(s).[/]")
            return 0

        selected_titles = ", ".join(ACTION_TITLES[a] for a in ACTION_ORDER if a in actions)
        if not config.dry_run and not args.yes:
            console.print()
            if not Confirm.ask(
                f"[bold yellow]{total} operation(s)[/] will be performed "
                f"([cyan]{escape(selected_titles)}[/]). Continue?",
                default=False,
                console=console,
            ):
                console.print("[yellow]Aborted - nothing was changed.[/]")
                return 0

        executor = Executor(client, config, ui)
        ui.reset()
        ui.set_total(total)
        ui.start("starting…")
        try:
            await executor.run(plan, actions)
        finally:
            ui.stop()

        _print_summary(console, executor)

        payload: dict[str, Any] = {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "version": __version__,
            "dry_run": config.dry_run,
            "actions": sorted(actions),
            "account": {"id": me.id, "username": me.username, "name": _account_label(me)},
            "settings": {
                "private_mode": config.private_mode,
                "block_privates": config.block_privates,
                "block_bots": config.block_bots,
                "purge_messages": config.purge_messages,
                "min_age_days": config.min_age_days,
                "limit": config.limit,
            },
            "summary": {action: {
                DONE: executor.counts[(action, DONE)],
                FAILED: executor.counts[(action, FAILED)],
                SKIPPED: executor.counts[(action, SKIPPED)],
            } for action in ACTION_ORDER},
            "totals": executor.totals(),
            "results": executor.results,
            "kept": [{"title": title, "reason": reason} for title, reason in plan.kept],
        }
        report_path = write_report(config.report_dir, payload)

        console.print(
            f"\n[dim]log[/]    {escape(str(config.log_path))}\n"
            f"[dim]report[/] {escape(str(report_path))}"
        )
        if config.dry_run:
            console.print("[yellow]Dry run - nothing was actually changed.[/]")

        return 0 if executor.totals()[FAILED] == 0 else 1
    finally:
        try:
            if client.is_connected():
                await client.disconnect()
        except Exception:  # pragma: no cover
            pass


def main() -> int:
    if sys.platform == "win32" and hasattr(asyncio, "WindowsSelectorEventLoopPolicy"):
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

    args = build_parser().parse_args()
    try:
        return asyncio.run(run(args))
    except KeyboardInterrupt:
        Console().print("\n[yellow]Cancelled.[/]")
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
