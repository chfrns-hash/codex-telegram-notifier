from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Final

DEFAULT_STATE_PATH: Final = "~/.codex-telegram-notifier-state.json"
DEFAULT_TELEGRAM_BASE_URL: Final = "https://api.telegram.org"


@dataclass(frozen=True, slots=True)
class ConfigError(Exception):
    message: str

    def __str__(self) -> str:
        return self.message


@dataclass(frozen=True, slots=True)
class TelegramConfig:
    token: str
    chat_id: str
    base_url: str


@dataclass(frozen=True, slots=True)
class UsageConfig:
    json_path: Path | None
    command: str | None


@dataclass(frozen=True, slots=True)
class AppConfig:
    telegram: TelegramConfig
    usage: UsageConfig
    state_path: Path


def load_config(
    env: Mapping[str, str],
    *,
    require_telegram: bool = True,
) -> AppConfig:
    token = env.get("TELEGRAM_BOT_TOKEN")
    chat_id = env.get("TELEGRAM_CHAT_ID")
    if require_telegram and not token:
        raise ConfigError(message="TELEGRAM_BOT_TOKEN is required")
    if require_telegram and not chat_id:
        raise ConfigError(message="TELEGRAM_CHAT_ID is required")
    return AppConfig(
        telegram=TelegramConfig(
            token=token or "",
            chat_id=chat_id or "",
            base_url=env.get("TELEGRAM_BASE_URL", DEFAULT_TELEGRAM_BASE_URL),
        ),
        usage=UsageConfig(
            json_path=_optional_path(env.get("CODEX_USAGE_JSON")),
            command=env.get("CODEX_USAGE_COMMAND"),
        ),
        state_path=Path(env.get("CODEX_NOTIFIER_STATE_PATH", DEFAULT_STATE_PATH)).expanduser(),
    )


def _optional_path(value: str | None) -> Path | None:
    if value is None or value == "":
        return None
    return Path(value).expanduser()
