# Telegram Account Cleaner

[![License: MITNC-1.0](https://img.shields.io/badge/License-MITNC--1.0-red.svg)](https://github.com/the-shop/mitnc/blob/main/LICENSE)

<p align="center">
  <img src="docs/logo-icon.png" width="110" alt="Telegram Cleaner logo">
</p>

<p align="center">
  <b>Leave groups · Leave channels · Delete private chats · Remove bots</b><br>
  <sub>A userbot for your own account, with a live terminal dashboard.</sub>
</p>

A self-bot (userbot) that cleans up **your own** Telegram account from the terminal.

It logs in as you, scans every dialog, shows you exactly what it found, and then —
only after you confirm — leaves groups, leaves channels, deletes private chats and
removes bots. Everything runs behind a live terminal dashboard with a rolling log,
and every run is written to a log file and a JSON report.

![Telegram Account Cleaner - live dashboard at the end of a run](docs/dashboard.svg)

> Dashboard generated with `python tools/make_screenshot.py` (sample data).


---

## ⚠️ Read this first

This program controls your account through the official MTProto API, exactly like
a third-party Telegram app would. That means:

- **Automating a user account can violate
  [Telegram's Terms of Service](https://telegram.org/tos).** Bulk
  leaving/deleting looks like spam to their anti-abuse systems. Use it on your own
  account, in small batches, and accept the risk.
- Deleting private chats with `revoke` **removes the history for both sides**.
  Leaving a group cannot be undone by the app.
- Always start with `--stats` and then `--dry-run`. The tool has strong safety
  rails, but it is still your finger on the button.

---

## Features

| | |
|---|---|
| **5 actions** | leave groups, leave channels, delete private chats, remove bots, or everything |
| **Dry run** | logs every action without touching the account |
| **Scan first** | shows counts + examples per category before anything happens |
| **Whitelist** | keep specific ids, `@usernames` or exact titles — plus contacts and Telegram itself |
| **Age filter** | only touch chats that have been silent for N days (`--older-than`) |
| **Block option** | optionally block users/bots after removing them, so they cannot message again |
| **Purge option** | delete your own messages inside a group/channel before leaving it |
| **Flood-safe** | delay + jitter between actions, automatic `FLOOD_WAIT` handling with retries |
| **Per-item errors** | one broken chat never stops the run; every item gets a status |
| **Live dashboard** | progress bar, counters and a rolling terminal log |
| **Logs + report** | rotating `logs/cleaner.log` and a JSON report per run |
| **Proxy support** | socks5 / socks4 / http, configured in `.env` |
| **2FA** | cloud password prompt (or from `.env`) |

---

## Requirements

- Python **3.9+** (tested on 3.13)
- `API_ID` / `API_HASH` from <https://my.telegram.org> → *API development tools*
- A Telegram account

## Install

```bash
git clone <this-repo> telegram-cleaner   # or just cd into the folder
cd telegram-cleaner

python3 -m venv .venv
source .venv/bin/activate                # Windows: .venv\Scripts\activate

pip install -r requirements.txt
```

## Configure

```bash
cp .env.example .env
$EDITOR .env
```

Minimum required:

```dotenv
API_ID=123456
API_HASH=0123456789abcdef0123456789abcdef
PHONE=+989121234567        # optional, you will be asked otherwise
```

Everything else is optional and documented inside `.env.example`. The most
important knobs:

| Variable | Default | Meaning |
|---|---|---|
| `PHONE` | *prompt* | login phone in international format |
| `PASSWORD` | *prompt* | 2FA / cloud password (prefer leaving empty) |
| `KEEP_CHATS` | — | comma separated ids / `@usernames` / exact titles to never touch |
| `KEEP_CONTACTS` | `true` | never delete 1:1 chats with people in your contacts |
| `MIN_AGE_DAYS` | `0` | only touch dialogs silent for N days |
| `PRIVATE_MODE` | `delete` | `delete` the dialog or `clear` only its history |
| `BLOCK_PRIVATES` | `false` | block the user after deleting the chat |
| `BLOCK_BOTS` | `true` | block the bot after removing it |
| `DELETE_OWNED_CHANNELS` | `false` | delete channels you created instead of leaving |
| `PURGE_MESSAGES` | `false` | delete your own messages before leaving a group/channel |
| `PURGE_LIMIT` | `0` | max messages purged per chat (`0` = all) |
| `DELAY` / `JITTER` | `1.5` / `0.7` | pause between actions (seconds) |
| `RETRIES` | `3` | retries per item after a flood wait |
| `FLOOD_EXTRA_WAIT` | `5` | extra seconds added to every flood wait |
| `PROXY_TYPE/HOST/PORT/USER/PASS` | — | optional proxy |

> `.env` and `*.session` are git-ignored. The session file is a full login token:
> treat it like a password and never share it.

## First run

```bash
python main.py --stats
```

You will be asked for your phone number (if not in `.env`) and the login code
Telegram sends you. The session is saved in `sessions/cleaner.session`, so you only
log in once.

---

## Usage

### Interactive (easiest)

```bash
python main.py
```

```
What do you want to clean?
  1) Leave groups (37)
  2) Leave channels (54)
  3) Delete private chats (120)
  4) Remove bots (18)
  5) Everything (229)
Select (numbers, comma separated) [5]:
```

Pick numbers (`1,3`), or `5` for everything, then confirm.

### Command line

```bash
# 1. see what exists, change nothing
python main.py --stats

# 2. rehearse everything
python main.py -a everything --dry-run

# 3. leave groups and channels only
python main.py -a groups -a channels

# 4. delete private chats older than 30 days, but keep two people
python main.py -a privates --older-than 30 --keep "Mom,@myboss,Work Team"

# 5. remove all bots, without blocking them
python main.py -a bots --no-block

# 6. test the machinery on 5 items per category, no confirmation prompt
python main.py -a everything --limit 5 -y --dry-run

# 7. same, but without the live dashboard (for tmux logs / CI)
python main.py -a everything --no-live
```

### What a finished run looks like

A real run on a real account — 114 actions, zero failures:

<p align="center">
  <img src="docs/run-results.png" alt="Results table from a real run: 114 done, 0 failed, 0 skipped" width="614">
</p>

And here is the full dashboard at the end of a (sample) run, live log included:

```
╭──────────────────────────────────────────────────────────────────────────────────────────────────╮
│  Telegram Account Cleaner  Mahdi @mahdi · id 1234567                                       LIVE  │
│ ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━ │
│ ▶ removing @stickers_bot                                        ok 225  fail 1  skip 3   229/229 │
╰──────────────────────────────────────────────────────────────────────────────────────────────────╯
╭─ live log ───────────────────────────────────────────────────────────────────────────────────────╮
│ 23:38:43 INFO Fetched 342 dialog(s)                                                              │
│ 23:38:43 INFO Plan: 63 group(s), 39 channel(s), 105 private chat(s), 22 bot(s), 113 kept         │
│ 23:38:43 SUCC Left Old Crypto Signals                                                            │
│ 23:38:43 SUCC Left Daily Deals 24/7                                                              │
│ 23:38:43 WARN Flood wait 34s on Big Meme Group - retry 1/3                                       │
│ 23:38:43 SUCC Left Big Meme Group                                                                │
│ 23:38:43 SUCC Deleted Ali Rezaei                                                                 │
│ 23:38:43 SUCC Removed @stickers_bot                                                              │
│ 23:38:43 INFO Finished: 225 done, 1 failed, 3 skipped in 268.4s                                  │
│                                                                                                  │
│                                                                                                  │
│                                                                                                  │
╰──────────────────────────────────────────────────────────────────────────────────────────────────╯
                Results  (268.4s)
┏━━━━━━━━━━━━━━━━━━━━━━┳━━━━━━┳━━━━━━━━┳━━━━━━━━━┓
┃ Action               ┃ Done ┃ Failed ┃ Skipped ┃
┡━━━━━━━━━━━━━━━━━━━━━━╇━━━━━━╇━━━━━━━━╇━━━━━━━━━┩
│ Leave groups         │   61 │      0 │       2 │
│ Leave channels       │   38 │      1 │       0 │
│ Delete private chats │  104 │      0 │       1 │
│ Remove bots          │   22 │      0 │       0 │
├──────────────────────┼──────┼────────┼─────────┤
│ Total                │  225 │      1 │       3 │
└──────────────────────┴──────┴────────┴─────────┘

Failures:
  x Crypto Signals VIP — CHANNEL_PRIVATE

log    logs/cleaner.log
report reports/report-20261215-220512.json
```

The same lines are appended to `logs/cleaner.log`, with timestamps and the module
that produced them:

```text
2026-12-15 23:38:41 | INFO     | tcleaner.planner       | Plan: 63 group(s), 39 channel(s), 105 private chat(s), 22 bot(s), 113 kept
2026-12-15 23:38:43 | SUCCESS  | tcleaner.actions       | Left Old Crypto Signals
2026-12-15 23:38:44 | SUCCESS  | tcleaner.actions       | Left Daily Deals 24/7
2026-12-15 23:39:05 | WARNING  | tcleaner.actions       | Flood wait 34s on Big Meme Group - retry 1/3
2026-12-15 23:39:39 | SUCCESS  | tcleaner.actions       | Left Big Meme Group
2026-12-15 23:42:51 | SUCCESS  | tcleaner.actions       | Deleted Ali Rezaei
2026-12-15 23:43:09 | ERROR    | tcleaner.actions       | Failed Crypto Signals VIP: CHANNEL_PRIVATE
2026-12-15 23:43:09 | INFO     | tcleaner.actions       | Finished: 225 done, 1 failed, 3 skipped in 268.4s
```

...and the JSON report keeps one record per chat, so nothing is guessed afterwards:

```json
{
  "generated_at": "2026-12-15T23:43:09+00:00",
  "dry_run": false,
  "actions": ["bots", "channels", "groups", "privates"],
  "totals": { "done": 225, "failed": 1, "skipped": 3 },
  "results": [
    {
      "action": "groups",
      "kind": "group_super",
      "id": 1234567890,
      "title": "Old Crypto Signals",
      "username": "oldcryptosignals",
      "status": "done",
      "detail": "",
      "at": "2026-12-15T23:38:43+00:00"
    },
    {
      "action": "channels",
      "kind": "channel",
      "id": 9876543210,
      "title": "Crypto Signals VIP",
      "status": "failed",
      "detail": "CHANNEL_PRIVATE",
      "at": "2026-12-15T23:43:09+00:00"
    }
  ],
  "kept": [{ "title": "Saved Messages", "reason": "not a chat / saved messages" }]
}
```

### What each action really does

| Action | Telegram call | Notes |
|---|---|---|
| Leave groups | `messages.DeleteChatUser` (basic) / `channels.LeaveChannel` (supergroup) | deactivated groups are removed instead |
| Leave channels | `channels.LeaveChannel` — or `channels.DeleteChannel` if you are the creator and `DELETE_OWNED_CHANNELS=true` | supergroups are never deleted |
| Delete private chats | `messages.DeleteHistory(revoke=true)` / `delete_dialog` | `PRIVATE_MODE=clear` keeps the dialog and wipes history only |
| Remove bots | `delete_dialog` + optional `contacts.Block` | blocking stops the bot from messaging you again |
| Everything | all of the above | order: groups → channels → private chats → bots |

---

## Safety rails

1. **`--stats`** never modifies anything.
2. **`--dry-run`** executes the full pipeline and logs every intended action.
3. **Confirmation prompt** with the exact operation count before a live run.
4. **Whitelist** — ids, `@usernames`, exact titles; `777000`, `BotFather`, `SpamBot`,
   Telegram support and Saved Messages are protected by default.
5. **Contacts protection** — 1:1 chats with saved contacts are skipped unless you
   pass `--no-keep-contacts`.
6. **Age filter** — `--older-than 30` ignores any chat with recent activity.
7. **`--limit N`** caps items per category for a safe test run.
8. **Rate limiting** — configurable delay + random jitter between actions.
9. **Flood handling** — `FLOOD_WAIT` sleeps the requested time (plus margin) and
   retries the same item instead of failing the run.
10. **Soft errors** (`ChannelPrivateError`, `UserPrivacyRestricted`, already left,
    etc.) are reported as *skipped*, not as failures.

## Logs and reports

- `logs/cleaner.log` — rotating (3 × 2 MB), same lines you see in the dashboard.
- `reports/report-YYYYMMDD-HHMMSS.json` — settings, per-action summary, and a
  record per item with `status` (`done` / `failed` / `skipped`), the error detail
  and a timestamp. Also contains the list of chats that were kept and why.

Exit codes: `0` success · `1` some items failed · `2` configuration error ·
`3` login error · `130` cancelled with Ctrl+C.

---

## Project structure

```
.
├── main.py                     # CLI, menu, confirmation, orchestration
├── tcleaner/
│   ├── config.py               # .env parsing, validation, CLI overrides
│   ├── telegram_client.py      # client creation, interactive login, 2FA
│   ├── planner.py              # dialog scanning + classification + plan
│   ├── actions.py              # the actual Telegram calls, retries, stats
│   ├── ui.py                   # rich live dashboard (progress + log panel)
│   ├── logging_setup.py        # file log + live log handlers
│   └── report.py               # JSON report writer
├── docs/
│   ├── logo.png                # full logo (mark + wordmark), transparent
│   ├── logo-icon.png           # icon only — the logo at the top of this README
│   ├── logo-avatar.png         # icon on #0D1117 — repo avatar / social preview
│   ├── dashboard.svg           # dashboard render (sample data)
│   ├── run-results.png         # results table from a real run
│   └── source/                 # original logo.jpeg + screenshot, untouched
├── tools/
│   ├── make_logo.py            # regenerates the three logo files from docs/source
│   └── make_screenshot.py      # regenerates docs/dashboard.svg (sample data)
├── .env.example                # every setting, documented
├── .gitignore                  # .env, sessions, logs, reports
├── LICENSE                     # MITNC-1.0
└── requirements.txt
```

## Troubleshooting

**`API_ID and API_HASH are required`** — you have no `.env`, or it is not in the
project root. `cp .env.example .env` and fill it in.

**`API_ID_INVALID` / `API_HASH_INVALID`** — the values must be copied exactly from
my.telegram.org, without quotes or spaces.

**Login code never arrives** — check the in-app Telegram service chat; if the code
was sent by SMS/call, wait for the countdown. `FLOOD_WAIT` on code requests can last
hours; do not hammer it.

**`database is locked`** — two instances are using the same session file. Close the
other one, or run with `--session other`.

**Everything is skipped with `CHANNEL_PRIVATE`** — you were already removed from
those channels; that is fine.

**`FLOOD_WAIT` loops** — increase `DELAY` (e.g. `3`), lower `--limit`, and run in
several sessions instead of one huge batch.

**Connection timeouts** — set the proxy variables in `.env`
(`pip install python-socks[asyncio]` is already in `requirements.txt`).

**I want my session gone** — delete `sessions/cleaner.session` and log in again.

## Ideas / extensions

- `--only-archived` to clean just the archive folder
- export the report to CSV
- a `--undo` note per run (leaving cannot be undone, but a list of what was left
  is useful for re-joining)
- scheduling via cron (`python main.py -a bots -y --no-live`)

---

## License

[MITNC-1.0](LICENSE) © 2026 Mahziyar Azimzadeh

> [!CAUTION]
> **No warranty. You are responsible for what this does to your account.**
> Automating a user account can break
> [Telegram's Terms of Service](https://telegram.org/tos), and bulk leaving or
> deleting can get the account rate-limited or banned. Use it on your own account,
> at your own risk.

