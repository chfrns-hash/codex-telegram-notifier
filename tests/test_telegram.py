from collections.abc import Iterator
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread
from typing import ClassVar
from urllib.parse import parse_qs

from codex_telegram_notifier.telegram import TelegramClient


@dataclass(frozen=True, slots=True)
class CapturedRequest:
    path: str
    body: str


class TelegramHandler(BaseHTTPRequestHandler):
    captured: ClassVar[list[CapturedRequest]] = []

    def do_POST(self) -> None:
        length = int(self.headers["Content-Length"])
        body = self.rfile.read(length).decode("utf-8")
        self.__class__.captured.append(CapturedRequest(path=self.path, body=body))
        self.send_response(200)
        self.end_headers()
        _ = self.wfile.write(b'{"ok":true}')

    def log_message(self, format: str, *args: str) -> None:
        return None


def running_server() -> Iterator[tuple[HTTPServer, str]]:
    TelegramHandler.captured = []
    server = HTTPServer(("127.0.0.1", 0), TelegramHandler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        address = server.server_address
        host = address[0]
        port = address[1]
        yield server, f"http://{host}:{port}"
    finally:
        server.shutdown()
        thread.join(timeout=1)
        server.server_close()


def test_telegram_client_posts_message_to_bot_api() -> None:
    # Given
    for _server, base_url in running_server():
        client = TelegramClient(token="secret-token", chat_id="chat-1", base_url=base_url)

        # When
        client.send_message("hello from codex")

        # Then
        assert len(TelegramHandler.captured) == 1
        request = TelegramHandler.captured[0]
        assert request.path == "/botsecret-token/sendMessage"
        body = parse_qs(request.body)
        assert body["chat_id"] == ["chat-1"]
        assert body["text"] == ["hello from codex"]
        assert body["disable_web_page_preview"] == ["true"]
        assert "parse_mode" not in body


def test_telegram_client_posts_html_parse_mode_when_message_contains_bold_tags() -> None:
    # Given
    for _server, base_url in running_server():
        client = TelegramClient(token="secret-token", chat_id="chat-1", base_url=base_url)

        # When
        client.send_message("<b>hello</b>")

        # Then
        assert len(TelegramHandler.captured) == 1
        body = parse_qs(TelegramHandler.captured[0].body)
        assert body["text"] == ["<b>hello</b>"]
        assert body["parse_mode"] == ["HTML"]
