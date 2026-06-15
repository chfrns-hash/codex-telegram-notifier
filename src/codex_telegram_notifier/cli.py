from __future__ import annotations

import os
import sys
from argparse import ArgumentParser, Namespace

from codex_telegram_notifier.alerts import decide_alerts
from codex_telegram_notifier.bot import BotRunner
from codex_telegram_notifier.config import load_config
from codex_telegram_notifier.notify import NotificationState, build_report
from codex_telegram_notifier.state import StateStore
from codex_telegram_notifier.telegram import TelegramClient, TelegramError
from codex_telegram_notifier.usage import (
    CommandUsageSource,
    JsonUsageSource,
    UsageSnapshot,
    read_latest_usage,
    session_paths,
)


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    match args.command:
        case "check":
            return _check(args)
        case "report":
            return _report(args)
        case "send-test":
            return _send_test(args)
        case "once":
            return _once(args)
        case "chat-ids":
            return _chat_ids(args)
        case "verify-bot":
            return _verify_bot(args)
        case "bot":
            return _bot(args)
        case _:
            parser.print_help()
            return 2


def _parser() -> ArgumentParser:
    parser = ArgumentParser(prog="codex-telegram-notifier")
    parser.add_argument("--usage-json")
    parser.add_argument("--usage-command")
    parser.add_argument("--state-path")
    subparsers = parser.add_subparsers(dest="command")
    check = subparsers.add_parser("check")
    check.add_argument("--dry-run", action="store_true")
    report = subparsers.add_parser("report")
    report.add_argument("--send", action="store_true")
    subparsers.add_parser("send-test")
    once = subparsers.add_parser("once")
    once.add_argument("--session-glob", required=True)
    once.add_argument("--dry-run", action="store_true")
    once.add_argument("--threshold-percent", type=float, default=25.0)
    once.add_argument("--weekly-threshold-percent", type=float, default=10.0)
    once.add_argument("--chat-id")
    once.add_argument("--telegram-base-url", default="https://api.telegram.org")
    subparsers.add_parser("chat-ids")
    subparsers.add_parser("verify-bot")
    bot = subparsers.add_parser("bot")
    bot.add_argument(
        "--session-glob",
        default=os.environ.get("CODEX_SESSION_GLOB", "~/.codex/sessions/**/*.jsonl"),
    )
    bot.add_argument("--threshold-percent", type=float, default=25.0)
    bot.add_argument("--weekly-threshold-percent", type=float, default=10.0)
    bot.add_argument("--poll-timeout", type=int, default=30)
    bot.add_argument("--idle-sleep", type=float, default=1.0)
    return parser


def _env_with_args(args: Namespace) -> dict[str, str]:
    env = dict(os.environ)
    if getattr(args, "usage_json", None) is not None:
        env["CODEX_USAGE_JSON"] = args.usage_json
    if getattr(args, "usage_command", None) is not None:
        env["CODEX_USAGE_COMMAND"] = args.usage_command
    if getattr(args, "state_path", None) is not None:
        env["CODEX_NOTIFIER_STATE_PATH"] = args.state_path
    return env


def _read_snapshot(args: Namespace) -> UsageSnapshot:
    config = load_config(_env_with_args(args), require_telegram=False)
    if config.usage.json_path is not None:
        return JsonUsageSource(config.usage.json_path).read()
    if config.usage.command is not None:
        return CommandUsageSource(config.usage.command).read()
    message = "Either --usage-json or CODEX_USAGE_JSON is required."
    raise SystemExit(message)


def _check(args: Namespace) -> int:
    config = load_config(_env_with_args(args), require_telegram=not args.dry_run)
    snapshot = _read_snapshot(args)
    state_store = StateStore(config.state_path)
    plan = decide_alerts(snapshot, current=state_store.read())
    if args.dry_run:
        print("\n\n".join(decision.message for decision in plan.decisions) or "No alerts due.")
        return 0
    client = TelegramClient(
        token=config.telegram.token,
        chat_id=config.telegram.chat_id,
        base_url=config.telegram.base_url,
    )
    for decision in plan.decisions:
        client.send_message(decision.message)
    state_store.write(plan.next_state)
    return 0


def _report(args: Namespace) -> int:
    config = load_config(_env_with_args(args), require_telegram=args.send)
    snapshot = _read_snapshot(args)
    if args.send:
        report = build_report(snapshot, threshold_percent=25.0)
        TelegramClient(
            token=config.telegram.token,
            chat_id=config.telegram.chat_id,
            base_url=config.telegram.base_url,
        ).send_message(report)
    else:
        print(snapshot.format_report())
    return 0


def _send_test(args: Namespace) -> int:
    config = load_config(_env_with_args(args))
    TelegramClient(
        token=config.telegram.token,
        chat_id=config.telegram.chat_id,
        base_url=config.telegram.base_url,
    ).send_message("✅ 코덱스 텔레그램 알림 테스트 메시지")
    return 0


def _once(args: Namespace) -> int:
    snapshot = read_latest_usage(session_paths(args.session_glob))
    if snapshot is None:
        print("No Codex usage data found.", file=sys.stderr)
        return 2
    report = build_report(
        snapshot,
        threshold_percent=args.threshold_percent,
        weekly_threshold_percent=args.weekly_threshold_percent,
    )
    if args.dry_run:
        print(report)
        return 0
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token:
        print("TELEGRAM_BOT_TOKEN is required", file=sys.stderr)
        return 2
    chat_id = args.chat_id or os.environ.get("TELEGRAM_CHAT_ID")
    if not chat_id:
        print("TELEGRAM_CHAT_ID or --chat-id is required", file=sys.stderr)
        return 2
    try:
        TelegramClient(
            token=token,
            base_url=args.telegram_base_url,
        ).send_message(chat_id=chat_id, text=report)
    except TelegramError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    return 0


def _chat_ids(args: Namespace) -> int:
    config = load_config(_env_with_args(args), require_telegram=False)
    token = config.telegram.token
    if not token:
        print("TELEGRAM_BOT_TOKEN is required", file=sys.stderr)
        return 2
    print(
        "\n".join(
            str(chat_id)
            for chat_id in TelegramClient(
                token=token,
                base_url=config.telegram.base_url,
            ).get_chat_ids()
        )
    )
    return 0


def _verify_bot(args: Namespace) -> int:
    config = load_config(_env_with_args(args), require_telegram=False)
    token = config.telegram.token
    if not token:
        print("TELEGRAM_BOT_TOKEN is required", file=sys.stderr)
        return 2
    TelegramClient(token=token, base_url=config.telegram.base_url).verify_bot()
    print("Telegram bot token is valid.")
    return 0


def _bot(args: Namespace) -> int:
    config = load_config(_env_with_args(args), require_telegram=False)
    if not config.telegram.token:
        print("TELEGRAM_BOT_TOKEN is required", file=sys.stderr)
        return 2
    allowed_chat_id = config.telegram.chat_id or None
    state_store = StateStore(config.state_path)
    state_store.ensure_private_permissions()
    should_migrate_state = state_store.needs_observed_reset_windows_migration()
    persisted_state = state_store.read()
    if allowed_chat_id is None and persisted_state.alert_chat_id is None:
        print("TELEGRAM_CHAT_ID or existing notifier state chat id is required", file=sys.stderr)
        return 2
    allowed_chat_id = allowed_chat_id or persisted_state.alert_chat_id
    if should_migrate_state:
        state_store.write(persisted_state)
    client = TelegramClient(
        token=config.telegram.token,
        chat_id=allowed_chat_id,
        base_url=config.telegram.base_url,
    )
    runner = BotRunner(
        gateway=client,
        allowed_chat_id=allowed_chat_id,
        usage_reader=lambda: read_latest_usage(session_paths(args.session_glob)),
        threshold_percent=args.threshold_percent,
        weekly_threshold_percent=args.weekly_threshold_percent,
        alerts_enabled=True,
        alert_chat_id=allowed_chat_id,
        notification_state=NotificationState(
            reset_notified=set(persisted_state.reset_notified),
            threshold_notified=set(persisted_state.threshold_notified),
            observed_reset_windows=set(persisted_state.observed_reset_windows),
        ),
        state_store=state_store,
    )
    print("코덱스 텔레그램 알림 봇이 실행 중입니다.", flush=True)
    runner.poll_forever(
        poll_timeout_seconds=args.poll_timeout,
        idle_sleep_seconds=args.idle_sleep,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
