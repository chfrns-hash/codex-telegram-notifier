from pathlib import Path

import pytest

from codex_telegram_notifier.config import ConfigError, load_config


def test_load_config_reads_telegram_secret_from_environment_when_present(
    tmp_path: Path,
) -> None:
    # Given
    env = {
        "TELEGRAM_BOT_TOKEN": "123:abc",
        "TELEGRAM_CHAT_ID": "456",
        "CODEX_USAGE_JSON": str(tmp_path / "usage.json"),
        "CODEX_NOTIFIER_STATE_PATH": str(tmp_path / "state.json"),
    }

    # When
    config = load_config(env)

    # Then
    assert config.telegram.token == "123:abc"
    assert config.telegram.chat_id == "456"
    assert config.usage.json_path == tmp_path / "usage.json"
    assert config.state_path == tmp_path / "state.json"


def test_load_config_rejects_missing_telegram_secret_when_required() -> None:
    # Given
    env = {"TELEGRAM_CHAT_ID": "456"}

    # When / Then
    with pytest.raises(ConfigError, match="TELEGRAM_BOT_TOKEN"):
        load_config(env)
