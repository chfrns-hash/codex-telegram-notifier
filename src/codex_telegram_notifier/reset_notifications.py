from __future__ import annotations

from codex_telegram_notifier.models import UsageSnapshot
from codex_telegram_notifier.notification_models import (
    NotificationState,
    UsageAlertNotifications,
    WindowResetNotification,
)
from codex_telegram_notifier.reset_keys import (
    latest_reset_timestamp,
    reset_key_prefix,
    timestamp_from_reset_key,
    window_label,
)
from codex_telegram_notifier.time_format import format_timestamp


def due_reset_notifications(
    snapshot: UsageSnapshot,
    *,
    now_timestamp: int,
    state: NotificationState,
) -> list[str]:
    notices: list[str] = []
    key = f"primary:{snapshot.primary.resets_at_timestamp}"
    if (
        snapshot.primary.resets_at_timestamp > 0
        and now_timestamp >= snapshot.primary.resets_at_timestamp
        and key not in state.reset_notified
    ):
        state.reset_notified.add(key)
        notices.append("✅ 5시간 코덱스 한도가 초기화되었습니다.")
    if snapshot.secondary is not None:
        secondary_key = f"secondary:{snapshot.secondary.resets_at_timestamp}"
        if (
            snapshot.secondary.resets_at_timestamp > 0
            and now_timestamp >= snapshot.secondary.resets_at_timestamp
            and secondary_key not in state.reset_notified
        ):
            state.reset_notified.add(secondary_key)
            notices.append("✅ 주간 코덱스 한도가 초기화되었습니다.")
    return notices


def due_window_reset_notifications(
    snapshot: UsageSnapshot,
    *,
    primary_threshold_percent: float,
    weekly_threshold_percent: float,
    state: NotificationState,
) -> list[str]:
    del primary_threshold_percent, weekly_threshold_percent
    notices: list[str] = []
    for notification in window_reset_notifications(snapshot, state=state):
        mark_window_reset_notified(state, notification)
        if notification.message is not None:
            notices.append(notification.message)
    return notices


def window_reset_notifications(
    snapshot: UsageSnapshot,
    *,
    state: NotificationState,
    now_timestamp: int | None = None,
    primary_threshold_percent: float | None = None,
    weekly_threshold_percent: float | None = None,
) -> list[WindowResetNotification]:
    del primary_threshold_percent, weekly_threshold_percent
    notifications: list[WindowResetNotification] = []
    primary_notice = _window_reset_notification(
        label="5시간",
        key_prefix="primary",
        timestamp=snapshot.primary.resets_at_timestamp,
        state=state,
        now_timestamp=now_timestamp,
    )
    if primary_notice is not None:
        _append_reset_notification(notifications, primary_notice)
    if snapshot.secondary is not None:
        secondary_notice = _window_reset_notification(
            label="주간",
            key_prefix="secondary",
            timestamp=snapshot.secondary.resets_at_timestamp,
            state=state,
            now_timestamp=now_timestamp,
        )
        if secondary_notice is not None:
            _append_reset_notification(notifications, secondary_notice)
    for due_notice in _observed_due_reset_notifications(
        state=state,
        now_timestamp=now_timestamp,
    ):
        _append_reset_notification(notifications, due_notice)
    return notifications


def due_observed_reset_notifications(
    *,
    state: NotificationState,
    now_timestamp: int,
) -> UsageAlertNotifications:
    return UsageAlertNotifications(
        reset_notifications=tuple(
            _observed_due_reset_notifications(
                state=state,
                now_timestamp=now_timestamp,
            ),
        ),
    )


def mark_window_reset_notified(
    state: NotificationState,
    notification: WindowResetNotification,
) -> None:
    observed_key = notification.observed_key or notification.key
    existing_observed_keys = {
        item
        for item in state.observed_reset_windows
        if item.startswith(f"{notification.key_prefix}:")
    }
    state.observed_reset_windows.difference_update(existing_observed_keys)
    state.observed_reset_windows.add(observed_key)
    if notification.message is not None:
        state.reset_notified.add(notification.key)


def _append_reset_notification(
    notifications: list[WindowResetNotification],
    notification: WindowResetNotification,
) -> None:
    if any(existing.key == notification.key for existing in notifications):
        return
    notifications.append(notification)


def _observed_due_reset_notifications(
    *,
    state: NotificationState,
    now_timestamp: int | None,
) -> list[WindowResetNotification]:
    if now_timestamp is None:
        return []
    notifications: list[WindowResetNotification] = []
    for key in sorted(state.observed_reset_windows):
        key_prefix = reset_key_prefix(key)
        if key_prefix is None or key in state.reset_notified:
            continue
        reset_timestamp = timestamp_from_reset_key(key, key_prefix=key_prefix)
        if reset_timestamp is None or reset_timestamp <= 0 or now_timestamp < reset_timestamp:
            continue
        label = window_label(key_prefix)
        notifications.append(
            WindowResetNotification(
                key=key,
                key_prefix=key_prefix,
                observed_key=key,
                reset_timestamp=reset_timestamp,
                message=(
                    f"✅ 코덱스 {label} 한도 초기화\n"
                    f"🔄 {label} 초기화: {format_timestamp(reset_timestamp)}"
                ),
            )
        )
    return notifications


def _window_reset_notification(
    *,
    label: str,
    key_prefix: str,
    timestamp: int,
    state: NotificationState,
    now_timestamp: int | None = None,
) -> WindowResetNotification | None:
    if timestamp <= 0:
        return None
    observed_key = f"{key_prefix}:{timestamp}"
    observed_keys = {
        item for item in state.observed_reset_windows if item.startswith(f"{key_prefix}:")
    }
    latest_observed_timestamp = latest_reset_timestamp(
        observed_keys,
        key_prefix=key_prefix,
    )
    if latest_observed_timestamp is None:
        return WindowResetNotification(
            message=None,
            key=observed_key,
            key_prefix=key_prefix,
            observed_key=observed_key,
            next_reset_timestamp=timestamp,
        )
    if timestamp < latest_observed_timestamp:
        return None
    if timestamp > latest_observed_timestamp:
        return _rollover_notification(
            label=label,
            key_prefix=key_prefix,
            observed_key=observed_key,
            timestamp=timestamp,
            latest_observed_timestamp=latest_observed_timestamp,
            state=state,
        )
    if now_timestamp is None or now_timestamp < timestamp:
        return None
    if observed_key in state.reset_notified:
        return None
    return _due_notification(
        label=label,
        key_prefix=key_prefix,
        key=observed_key,
        observed_key=observed_key,
        reset_timestamp=timestamp,
    )


def _rollover_notification(
    *,
    label: str,
    key_prefix: str,
    observed_key: str,
    timestamp: int,
    latest_observed_timestamp: int,
    state: NotificationState,
) -> WindowResetNotification:
    sent_key = f"{key_prefix}:{latest_observed_timestamp}"
    if sent_key in state.reset_notified:
        return WindowResetNotification(
            message=None,
            key=observed_key,
            key_prefix=key_prefix,
            observed_key=observed_key,
            next_reset_timestamp=timestamp,
        )
    return _due_notification(
        label=label,
        key_prefix=key_prefix,
        key=sent_key,
        observed_key=observed_key,
        reset_timestamp=latest_observed_timestamp,
        next_reset_timestamp=timestamp,
    )


def _due_notification(
    *,
    label: str,
    key_prefix: str,
    key: str,
    observed_key: str,
    reset_timestamp: int,
    next_reset_timestamp: int | None = None,
) -> WindowResetNotification:
    lines = [
        f"✅ 코덱스 {label} 한도 초기화",
        f"🔄 {label} 초기화: {format_timestamp(reset_timestamp)}",
    ]
    if next_reset_timestamp is not None and next_reset_timestamp != reset_timestamp:
        lines.append(f"🔄 다음 {label} 초기화: {format_timestamp(next_reset_timestamp)}")
    return WindowResetNotification(
        key=key,
        key_prefix=key_prefix,
        observed_key=observed_key,
        reset_timestamp=reset_timestamp,
        next_reset_timestamp=next_reset_timestamp,
        message="\n".join(lines),
    )
