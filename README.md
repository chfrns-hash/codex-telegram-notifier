# Codex Telegram Notifier

Small Python app for reporting Codex token usage and reset windows through a Telegram bot. Bot credentials are read only from environment variables or CLI-provided environment, never from source code.

## Usage Sources

The app supports two local usage surfaces:

1. `codex-notifier once` reads Codex session JSONL files from `~/.codex/sessions/**/rollout-*.jsonl`-style paths and extracts `token_count` events with rate-limit reset metadata.
2. `codex-telegram-notifier check` reads a JSON snapshot file or JSON-producing command configured with `CODEX_USAGE_JSON` or `CODEX_USAGE_COMMAND`.

Example JSON snapshot:

```json
{
  "used_tokens": 9500,
  "remaining_tokens": 500,
  "token_limit": 10000,
  "initialized_at": "2026-06-05T09:00:00+09:00",
  "reset_at": "2026-06-05T14:00:00+09:00"
}
```

## Telegram Use

The bot service is intended to stay running through systemd. It sends automatic
Telegram alerts when a known 5-hour or weekly reset window becomes due. Reset
alerts are event-only messages and do not include the last usage report.

Threshold alerts are sent only from a fresh usage snapshot. A snapshot is fresh
when its observed timestamp is no older than 15 minutes; stale snapshots do not
mark threshold alerts as sent.

In Telegram, send:

```text
/usage
```

`TELEGRAM_CHAT_ID` or an existing notifier state chat id is required for the
background bot. Commands from other chats are ignored. `/usage` replies with the
current usage report. If the newest usage snapshot is stale, the reply includes a
warning, but it does not expose the local source path or raw observed timestamp.

Other commands:

```text
/status
/help
```

The bot writes local notifier state with private file permissions because it
contains the alert chat id.

## Terminal Commands

```bash
uv run --extra dev python -m codex_notifier.cli once \
  --session-glob "$HOME/.codex/sessions/**/*.jsonl" \
  --dry-run
```

```bash
uv run --extra dev python -m codex_telegram_notifier \
  --usage-json ./usage.json \
  check --dry-run
```

```bash
TELEGRAM_BOT_TOKEN=... TELEGRAM_CHAT_ID=... \
uv run python -m codex_telegram_notifier \
  --usage-json ./usage.json \
  check
```

## Environment

Use `.env.example` as the variable list. The application does not load `.env` files by itself; export the variables in your shell or process manager.

For a user service, point `EnvironmentFile` at your local `.env` path, for example:

```text
/path/to/codex-telegram-notifier/.env
```
