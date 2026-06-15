from __future__ import annotations

from codex_telegram_notifier.models import UsageSnapshot
from codex_telegram_notifier.notification_models import (
    ThresholdNotification,
    UsageAlertNotifications,
    WindowResetNotification,
)
from codex_telegram_notifier.report import build_report
from codex_telegram_notifier.reset_keys import timestamp_from_reset_key, window_label
from codex_telegram_notifier.time_format import format_timestamp


def build_usage_alert_message(
    snapshot: UsageSnapshot,
    notifications: UsageAlertNotifications,
    *,
    primary_threshold_percent: float,
    weekly_threshold_percent: float,
) -> str | None:
    reasons = _reset_reasons(notifications)
    for notification in notifications.threshold_notifications:
        reason = _format_threshold_reason(
            notification,
            snapshot,
            primary_threshold_percent=primary_threshold_percent,
            weekly_threshold_percent=weekly_threshold_percent,
        )
        if reason is not None:
            reasons.append(reason)
    if not reasons:
        return None
    if not notifications.threshold_notifications:
        return "\n".join(["📣 코덱스 사용량 알림", *reasons])
    report = build_report(
        snapshot,
        threshold_percent=primary_threshold_percent,
        weekly_threshold_percent=weekly_threshold_percent,
    )
    return "\n".join(["📣 코덱스 사용량 알림", *reasons, "", report])


def build_reset_alert_message(notifications: UsageAlertNotifications) -> str | None:
    reasons = _reset_reasons(notifications)
    if not reasons:
        return None
    return "\n".join(["📣 코덱스 사용량 알림", *reasons])


def _reset_reasons(notifications: UsageAlertNotifications) -> list[str]:
    reasons: list[str] = []
    for notification in notifications.reset_notifications:
        reason = _format_reset_reason(notification)
        if reason is not None:
            reasons.append(reason)
    return reasons


def _format_reset_reason(notification: WindowResetNotification) -> str | None:
    if notification.message is None:
        return None
    label = window_label(notification.key_prefix)
    reset_timestamp = notification.reset_timestamp
    if reset_timestamp is None:
        reset_timestamp = timestamp_from_reset_key(
            notification.key,
            key_prefix=notification.key_prefix,
        )
    if reset_timestamp is None:
        return f"✅ 코덱스 {label} 한도 초기화"
    lines = [
        f"✅ 코덱스 {label} 한도 초기화",
        f"🔄 {label} 초기화: {format_timestamp(reset_timestamp)}",
    ]
    if (
        notification.next_reset_timestamp is not None
        and notification.next_reset_timestamp != reset_timestamp
    ):
        lines.append(
            f"🔄 다음 {label} 초기화: {format_timestamp(notification.next_reset_timestamp)}"
        )
    return "\n".join(lines)


def _format_threshold_reason(
    notification: ThresholdNotification,
    snapshot: UsageSnapshot,
    *,
    primary_threshold_percent: float,
    weekly_threshold_percent: float,
) -> str | None:
    if notification.key.startswith("primary-threshold:"):
        label = "5시간"
        remaining_percent = snapshot.primary.remaining_percent
        threshold_percent = primary_threshold_percent
    elif notification.key.startswith("secondary-threshold:") and snapshot.secondary is not None:
        label = "주간"
        remaining_percent = snapshot.secondary.remaining_percent
        threshold_percent = weekly_threshold_percent
    else:
        return None
    return (
        f"🚨 코덱스 {label} 한도 알림\n"
        f"⚠️ {label} 한도 잔여: {remaining_percent:.1f}% ({threshold_percent:.1f}% 미만)"
    )
