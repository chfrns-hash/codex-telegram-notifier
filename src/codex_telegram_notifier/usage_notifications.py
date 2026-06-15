from __future__ import annotations

from codex_telegram_notifier.models import UsageSnapshot
from codex_telegram_notifier.notification_models import (
    NotificationState,
    UsageAlertNotifications,
)
from codex_telegram_notifier.reset_notifications import window_reset_notifications
from codex_telegram_notifier.threshold_notifications import threshold_notifications


def due_usage_notifications(
    snapshot: UsageSnapshot,
    *,
    primary_threshold_percent: float,
    weekly_threshold_percent: float,
    state: NotificationState,
    now_timestamp: int | None = None,
    include_thresholds: bool = True,
) -> UsageAlertNotifications:
    return UsageAlertNotifications(
        reset_notifications=tuple(
            window_reset_notifications(
                snapshot,
                primary_threshold_percent=primary_threshold_percent,
                weekly_threshold_percent=weekly_threshold_percent,
                state=state,
                now_timestamp=now_timestamp,
            ),
        ),
        threshold_notifications=tuple(
            threshold_notifications(
                snapshot,
                primary_threshold_percent=primary_threshold_percent,
                weekly_threshold_percent=weekly_threshold_percent,
                state=state,
            )
            if include_thresholds
            else ()
        ),
    )
