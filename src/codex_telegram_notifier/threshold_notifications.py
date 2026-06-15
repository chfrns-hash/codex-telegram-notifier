from __future__ import annotations

from codex_telegram_notifier.models import UsageSnapshot
from codex_telegram_notifier.notification_models import (
    NotificationState,
    ThresholdNotification,
)
from codex_telegram_notifier.report import build_report, format_optional_reset_block


def due_threshold_notifications(
    snapshot: UsageSnapshot,
    *,
    primary_threshold_percent: float,
    weekly_threshold_percent: float,
    state: NotificationState,
) -> list[str]:
    notices: list[str] = []
    for notification in threshold_notifications(
        snapshot,
        primary_threshold_percent=primary_threshold_percent,
        weekly_threshold_percent=weekly_threshold_percent,
        state=state,
    ):
        mark_threshold_notified(state, notification)
        notices.append(notification.message)
    return notices


def threshold_notifications(
    snapshot: UsageSnapshot,
    *,
    primary_threshold_percent: float,
    weekly_threshold_percent: float,
    state: NotificationState,
) -> list[ThresholdNotification]:
    notices: list[ThresholdNotification] = []
    if (
        snapshot.primary.window_minutes > 0
        and snapshot.primary.remaining_percent < primary_threshold_percent
    ):
        key = f"primary-threshold:{snapshot.primary.resets_at_timestamp}"
        if key not in state.threshold_notified:
            notices.append(
                ThresholdNotification(
                    key=key,
                    message=_primary_threshold_message(
                        snapshot,
                        primary_threshold_percent=primary_threshold_percent,
                        weekly_threshold_percent=weekly_threshold_percent,
                    ),
                )
            )
    if (
        snapshot.secondary is not None
        and snapshot.secondary.remaining_percent < weekly_threshold_percent
    ):
        key = f"secondary-threshold:{snapshot.secondary.resets_at_timestamp}"
        if key not in state.threshold_notified:
            notices.append(
                ThresholdNotification(
                    key=key,
                    message=_weekly_threshold_message(
                        snapshot,
                        primary_threshold_percent=primary_threshold_percent,
                        weekly_threshold_percent=weekly_threshold_percent,
                    ),
                )
            )
    return notices


def mark_threshold_notified(
    state: NotificationState,
    notification: ThresholdNotification,
) -> None:
    state.threshold_notified.add(notification.key)


def _primary_threshold_message(
    snapshot: UsageSnapshot,
    *,
    primary_threshold_percent: float,
    weekly_threshold_percent: float,
) -> str:
    report = build_report(
        snapshot,
        threshold_percent=primary_threshold_percent,
        weekly_threshold_percent=weekly_threshold_percent,
    )
    return (
        "🚨 코덱스 5시간 한도 알림\n"
        f"⚠️ 5시간 한도 잔여: {snapshot.primary.remaining_percent:.1f}% "
        f"({primary_threshold_percent:.1f}% 미만)\n"
        f"{format_optional_reset_block('5시간', snapshot.primary.resets_at_timestamp)}"
        f"{report}"
    )


def _weekly_threshold_message(
    snapshot: UsageSnapshot,
    *,
    primary_threshold_percent: float,
    weekly_threshold_percent: float,
) -> str:
    if snapshot.secondary is None:
        raise RuntimeError("weekly threshold message requires secondary window")
    report = build_report(
        snapshot,
        threshold_percent=primary_threshold_percent,
        weekly_threshold_percent=weekly_threshold_percent,
    )
    return (
        "🚨 코덱스 주간 한도 알림\n"
        f"⚠️ 주간 한도 잔여: {snapshot.secondary.remaining_percent:.1f}% "
        f"({weekly_threshold_percent:.1f}% 미만)\n"
        f"{format_optional_reset_block('주간', snapshot.secondary.resets_at_timestamp)}"
        f"{report}"
    )
