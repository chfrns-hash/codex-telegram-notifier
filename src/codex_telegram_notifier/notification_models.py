from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(slots=True)
class NotificationState:
    reset_notified: set[str] = field(default_factory=set)
    threshold_notified: set[str] = field(default_factory=set)
    observed_reset_windows: set[str] = field(default_factory=set)


@dataclass(frozen=True, slots=True)
class WindowResetNotification:
    message: str | None
    key: str
    key_prefix: str
    observed_key: str | None = None
    reset_timestamp: int | None = None
    next_reset_timestamp: int | None = None


@dataclass(frozen=True, slots=True)
class ThresholdNotification:
    message: str
    key: str


@dataclass(frozen=True, slots=True)
class UsageAlertNotifications:
    reset_notifications: tuple[WindowResetNotification, ...] = ()
    threshold_notifications: tuple[ThresholdNotification, ...] = ()

    def has_due_state(self) -> bool:
        return bool(self.reset_notifications or self.threshold_notifications)
