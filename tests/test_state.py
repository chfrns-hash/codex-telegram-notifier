import json
from pathlib import Path

from codex_telegram_notifier.state import NotifierState, StateStore


def test_state_store_round_trips_bot_alert_state_when_written(tmp_path: Path) -> None:
    store = StateStore(tmp_path / "state.json")
    state = NotifierState(
        last_reset_at="2026-06-05T14:00:00+09:00",
        alert_chat_id="12345",
        reset_notified=("primary:1780632000",),
        threshold_notified=("secondary-threshold:1780848000",),
        observed_reset_windows=("primary:1780650000", "secondary:1780848000"),
    )

    store.write(state)

    assert store.read() == state


def test_state_store_migrates_legacy_reset_notified_to_observed_windows(
    tmp_path: Path,
) -> None:
    state_path = tmp_path / "state.json"
    state_path.write_text(
        json.dumps(
            {
                "last_reset_at": None,
                "alert_chat_id": "12345",
                "reset_notified": ["primary:1780632000"],
                "threshold_notified": [],
            },
        ),
        encoding="utf-8",
    )

    state = StateStore(state_path).read()

    assert state.reset_notified == ("primary:1780632000",)
    assert state.observed_reset_windows == ("primary:1780632000",)


def test_state_store_detects_legacy_observed_reset_windows_migration(
    tmp_path: Path,
) -> None:
    state_path = tmp_path / "state.json"
    state_path.write_text(
        json.dumps(
            {
                "last_reset_at": None,
                "alert_chat_id": "12345",
                "reset_notified": ["primary:1780632000"],
                "threshold_notified": [],
            },
        ),
        encoding="utf-8",
    )
    store = StateStore(state_path)

    assert store.needs_observed_reset_windows_migration()

    store.write(store.read())

    assert not store.needs_observed_reset_windows_migration()


def test_state_store_writes_private_file_permissions(tmp_path: Path) -> None:
    state_path = tmp_path / "state.json"

    StateStore(state_path).write(NotifierState(alert_chat_id="12345"))

    assert state_path.stat().st_mode & 0o777 == 0o600
