import json
from dataclasses import dataclass
from pathlib import Path

PRIVATE_STATE_MODE = 0o600

type _JsonValue = None | bool | int | float | str | list[_JsonValue] | dict[str, _JsonValue]


@dataclass(frozen=True, slots=True)
class NotifierState:
    last_reset_at: str | None = None
    alert_chat_id: str | None = None
    reset_notified: tuple[str, ...] = ()
    threshold_notified: tuple[str, ...] = ()
    observed_reset_windows: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class StateStore:
    path: Path

    def ensure_private_permissions(self) -> None:
        try:
            self.path.chmod(PRIVATE_STATE_MODE)
        except FileNotFoundError:
            return

    def needs_observed_reset_windows_migration(self) -> bool:
        try:
            raw: _JsonValue = json.loads(self.path.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            return False
        return isinstance(raw, dict) and "observed_reset_windows" not in raw

    def read(self) -> NotifierState:
        try:
            raw: _JsonValue = json.loads(self.path.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            return NotifierState()
        if not isinstance(raw, dict):
            return NotifierState()
        last_reset_at = raw.get("last_reset_at")
        alert_chat_id = raw.get("alert_chat_id")
        reset_notified = _str_tuple(raw.get("reset_notified"))
        observed_reset_windows = (
            reset_notified
            if "observed_reset_windows" not in raw
            else _str_tuple(raw.get("observed_reset_windows"))
        )
        return NotifierState(
            last_reset_at=last_reset_at if isinstance(last_reset_at, str) else None,
            alert_chat_id=alert_chat_id if isinstance(alert_chat_id, str) else None,
            reset_notified=reset_notified,
            threshold_notified=_str_tuple(raw.get("threshold_notified")),
            observed_reset_windows=observed_reset_windows,
        )

    def write(self, state: NotifierState) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(
            json.dumps(
                {
                    "last_reset_at": state.last_reset_at,
                    "alert_chat_id": state.alert_chat_id,
                    "reset_notified": list(state.reset_notified),
                    "threshold_notified": list(state.threshold_notified),
                    "observed_reset_windows": list(state.observed_reset_windows),
                },
                indent=2,
                sort_keys=True,
            ),
            encoding="utf-8",
        )
        self.ensure_private_permissions()


def _str_tuple(value: _JsonValue) -> tuple[str, ...]:
    if not isinstance(value, list):
        return ()
    return tuple(item for item in value if isinstance(item, str))
