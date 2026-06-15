from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Final
from urllib import error, parse, request

from codex_telegram_notifier.bot import TelegramUpdate

DEFAULT_BASE_URL: Final = "https://api.telegram.org"
HTML_BOLD_OPEN: Final = "<b>"


@dataclass(frozen=True, slots=True)
class TelegramError(RuntimeError):
    message: str

    def __str__(self) -> str:
        return self.message


@dataclass(frozen=True, slots=True)
class TelegramClient:
    token: str
    chat_id: str | None = None
    base_url: str = DEFAULT_BASE_URL
    timeout_seconds: float = 10.0

    def send_message(self, text: str | None = None, *, chat_id: str | None = None) -> None:
        target = chat_id or self.chat_id
        if target is None or target == "":
            raise TelegramError(message="chat_id is required")
        if text is None:
            raise TelegramError(message="text is required")
        payload = self._message_payload(target=target, text=text)
        if chat_id is None:
            self._post_form("sendMessage", payload | {"disable_web_page_preview": "true"})
            return
        self._post_json("sendMessage", payload)

    def get_chat_ids(self) -> list[int]:
        response = self._post_json("getUpdates", {})
        result = response.get("result")
        if not isinstance(result, list):
            return []
        chat_ids: list[int] = []
        for item in result:
            if not isinstance(item, dict):
                continue
            message = item.get("message")
            if not isinstance(message, dict):
                continue
            chat = message.get("chat")
            if not isinstance(chat, dict):
                continue
            found = chat.get("id")
            if isinstance(found, int):
                chat_ids.append(found)
        return chat_ids

    def get_updates(self, *, offset: int | None, timeout_seconds: int) -> list[TelegramUpdate]:
        payload: dict[str, str] = {"timeout": str(timeout_seconds)}
        if offset is not None:
            payload["offset"] = str(offset)
        return self.parse_updates(self._post_json("getUpdates", payload))

    def verify_bot(self) -> None:
        self._post_json("getMe", {})

    @staticmethod
    def _message_payload(*, target: str, text: str) -> dict[str, str]:
        payload = {"chat_id": target, "text": text}
        if HTML_BOLD_OPEN in text:
            payload["parse_mode"] = "HTML"
        return payload

    @staticmethod
    def parse_updates(payload: dict[str, object]) -> list[TelegramUpdate]:
        result = payload.get("result")
        if not isinstance(result, list):
            return []
        updates: list[TelegramUpdate] = []
        for item in result:
            if not isinstance(item, dict):
                continue
            update_id = item.get("update_id")
            message = item.get("message")
            if not isinstance(update_id, int) or not isinstance(message, dict):
                continue
            chat = message.get("chat")
            text = message.get("text")
            if not isinstance(chat, dict) or not isinstance(text, str):
                continue
            chat_id = chat.get("id")
            if isinstance(chat_id, int | str):
                updates.append(TelegramUpdate(update_id=update_id, chat_id=str(chat_id), text=text))
        return updates

    def _post_form(self, method: str, payload: dict[str, str]) -> dict[str, object]:
        encoded = parse.urlencode(payload).encode("utf-8")
        return self._post_raw(method, encoded, "application/x-www-form-urlencoded")

    def _post_json(self, method: str, payload: dict[str, str]) -> dict[str, object]:
        encoded = json.dumps(payload).encode("utf-8")
        return self._post_raw(method, encoded, "application/json")

    def _post_raw(self, method: str, payload: bytes, content_type: str) -> dict[str, object]:
        url = f"{self.base_url.rstrip('/')}/bot{self.token}/{method}"
        http_request = request.Request(
            url,
            data=payload,
            headers={"Content-Type": content_type},
            method="POST",
        )
        try:
            with request.urlopen(http_request, timeout=self.timeout_seconds) as response:
                body = response.read().decode("utf-8")
        except error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            raise TelegramError(message=f"HTTP {exc.code}: {body}") from exc
        except (TimeoutError, error.URLError) as exc:
            raise TelegramError(message=str(exc)) from exc
        decoded = json.loads(body or "{}")
        if not isinstance(decoded, dict):
            raise TelegramError(message="Telegram response was not a JSON object")
        if decoded.get("ok") is False:
            raise TelegramError(message=str(decoded.get("description", "Telegram request failed")))
        return decoded
