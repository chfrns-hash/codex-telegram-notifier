from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import ClassVar


class CaptureHandler(BaseHTTPRequestHandler):
    requests: ClassVar[list[tuple[str, dict[str, str]]]] = []

    def do_POST(self) -> None:
        length = int(self.headers.get("content-length", "0"))
        body = self.rfile.read(length).decode("utf-8")
        payload = json.loads(body)
        self.__class__.requests.append((self.path, payload))
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.end_headers()
        self.wfile.write(b'{"ok":true,"result":{"message_id":1}}')

    def log_message(self, format: str, *args: str) -> None:
        return


def test_cli_once_dry_run_when_usage_exists(tmp_path: Path) -> None:
    session = tmp_path / "rollout.jsonl"
    event = {
        "timestamp": "2026-06-05T00:30:00.000Z",
        "type": "event_msg",
        "payload": {
            "type": "token_count",
            "info": {
                "total_token_usage": {"total_tokens": 1900},
                "last_token_usage": {"total_tokens": 100},
                "model_context_window": 2000,
            },
            "rate_limits": {
                "primary": {"used_percent": 96.0, "window_minutes": 300, "resets_at": 1780632000},
                "plan_type": "pro",
            },
        },
    }
    session.write_text(json.dumps(event) + "\n", encoding="utf-8")

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "codex_notifier.cli",
            "once",
            "--session-glob",
            str(session),
            "--dry-run",
            "--threshold-percent",
            "10",
        ],
        cwd=Path(__file__).resolve().parents[1],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0
    assert "🚦 상태: 🔴 한도 임박" in result.stdout
    assert "컨텍스트 잔여:" not in result.stdout
    assert "<b>⏱ 5시간 한도: 4.0% 남음 (96.0% 사용)</b>" in result.stdout
    assert "<b>📅 주간 한도:" not in result.stdout
    assert "🔄 5시간 초기화: 06/05 13:00" in result.stdout
    assert "데이터 없음" not in result.stdout


def test_cli_once_sends_to_telegram_chat_id_from_environment(tmp_path: Path) -> None:
    session = tmp_path / "rollout.jsonl"
    event = {
        "timestamp": "2026-06-05T00:30:00.000Z",
        "type": "event_msg",
        "payload": {
            "type": "token_count",
            "info": {
                "total_token_usage": {"total_tokens": 1500},
                "last_token_usage": {"total_tokens": 100},
                "model_context_window": 2000,
            },
            "rate_limits": {
                "primary": {"used_percent": 88.0, "window_minutes": 300, "resets_at": 1780632000},
                "plan_type": "pro",
            },
        },
    }
    session.write_text(json.dumps(event) + "\n", encoding="utf-8")
    CaptureHandler.requests = []
    server = ThreadingHTTPServer(("127.0.0.1", 0), CaptureHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base_url = f"http://127.0.0.1:{server.server_port}"
    env = os.environ | {
        "TELEGRAM_BOT_TOKEN": "test-token",
        "TELEGRAM_CHAT_ID": "chat-from-env",
    }

    try:
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "codex_notifier.cli",
                "once",
                "--session-glob",
                str(session),
                "--telegram-base-url",
                base_url,
            ],
            cwd=Path(__file__).resolve().parents[1],
            env=env,
            text=True,
            capture_output=True,
            check=False,
        )
    finally:
        server.shutdown()
        thread.join(timeout=5)
        server.server_close()

    assert result.returncode == 0
    assert len(CaptureHandler.requests) == 1
    path, payload = CaptureHandler.requests[0]
    assert path == "/bottest-token/sendMessage"
    assert payload["chat_id"] == "chat-from-env"
    assert payload["parse_mode"] == "HTML"
    assert "📊 코덱스 사용량 알림" in payload["text"]
    assert str(session) not in payload["text"]
    assert "📁 출처:" not in payload["text"]
    assert "🕘" not in payload["text"]
    assert "컨텍스트 잔여:" not in payload["text"]
    assert "<b>⏱ 5시간 한도: 12.0% 남음 (88.0% 사용)</b>" in payload["text"]
    assert "🔄 5시간 초기화: 06/05 13:00" in payload["text"]
