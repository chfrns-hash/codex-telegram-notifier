import json
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import ClassVar
from urllib import parse


class FailFirstSendHandler(BaseHTTPRequestHandler):
    requests: ClassVar[list[tuple[str, dict[str, str]]]] = []
    failures_remaining: ClassVar[int] = 1

    def do_POST(self) -> None:
        length = int(self.headers.get("content-length", "0"))
        body = self.rfile.read(length).decode("utf-8")
        payload = {key: values[0] for key, values in parse.parse_qs(body).items()}
        self.__class__.requests.append((self.path, payload))
        if self.__class__.failures_remaining > 0:
            self.__class__.failures_remaining -= 1
            self.send_response(500)
            self.send_header("content-type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"ok":false,"description":"temporary failure"}')
            return
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.end_headers()
        self.wfile.write(b'{"ok":true,"result":{"message_id":1}}')

    def log_message(self, format: str, *args: str) -> None:
        return


def test_cli_check_dry_run_ignores_legacy_low_token_threshold(
    tmp_path: Path,
) -> None:
    # Given
    usage_file = tmp_path / "usage.json"
    state_file = tmp_path / "state.json"
    usage_file.write_text(
        json.dumps(
            {
                "used_tokens": 9500,
                "remaining_tokens": 500,
                "token_limit": 10000,
                "initialized_at": "2026-06-05T09:00:00+09:00",
                "reset_at": "2026-06-05T14:00:00+09:00",
            }
        ),
        encoding="utf-8",
    )

    # When
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "codex_telegram_notifier",
            "--usage-json",
            str(usage_file),
            "--state-path",
            str(state_file),
            "check",
            "--dry-run",
        ],
        check=True,
        capture_output=True,
        text=True,
    )

    # Then
    assert completed.stdout.strip() == "No alerts due."
    assert not state_file.exists()


def test_cli_check_retries_reset_alert_after_telegram_send_failure(tmp_path: Path) -> None:
    # Given
    usage_file = tmp_path / "usage.json"
    state_file = tmp_path / "state.json"
    usage_file.write_text(
        json.dumps(
            {
                "used_tokens": 100,
                "remaining_tokens": 9900,
                "token_limit": 10000,
                "initialized_at": "2026-06-05T14:00:00+09:00",
                "reset_at": "2026-06-05T19:00:00+09:00",
            }
        ),
        encoding="utf-8",
    )
    state_file.write_text(
        json.dumps(
            {
                "last_reset_at": "2026-06-05T14:00:00+09:00",
                "alert_chat_id": None,
                "reset_notified": [],
                "threshold_notified": [],
            }
        ),
        encoding="utf-8",
    )
    FailFirstSendHandler.requests = []
    FailFirstSendHandler.failures_remaining = 1
    server = ThreadingHTTPServer(("127.0.0.1", 0), FailFirstSendHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    env = os.environ | {
        "TELEGRAM_BOT_TOKEN": "test-token",
        "TELEGRAM_CHAT_ID": "chat-from-env",
        "TELEGRAM_BASE_URL": f"http://127.0.0.1:{server.server_port}",
    }

    try:
        first = subprocess.run(
            [
                sys.executable,
                "-m",
                "codex_telegram_notifier",
                "--usage-json",
                str(usage_file),
                "--state-path",
                str(state_file),
                "check",
            ],
            env=env,
            text=True,
            capture_output=True,
            check=False,
        )
        second = subprocess.run(
            [
                sys.executable,
                "-m",
                "codex_telegram_notifier",
                "--usage-json",
                str(usage_file),
                "--state-path",
                str(state_file),
                "check",
            ],
            env=env,
            text=True,
            capture_output=True,
            check=False,
        )
    finally:
        server.shutdown()
        thread.join(timeout=5)
        server.server_close()

    # Then
    assert first.returncode != 0
    assert second.returncode == 0
    assert len(FailFirstSendHandler.requests) == 2
    sent_text = FailFirstSendHandler.requests[1][1]["text"]
    assert "✅ 코덱스 한도 초기화" in sent_text
    assert str(usage_file) not in sent_text
    assert "📁 출처:" not in sent_text
    assert "🕘" not in sent_text


def test_cli_help_lists_bot_command() -> None:
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "codex_notifier.cli",
            "--help",
        ],
        check=True,
        capture_output=True,
        text=True,
    )

    assert "{check,report,send-test,once,chat-ids,verify-bot,bot}" in completed.stdout
