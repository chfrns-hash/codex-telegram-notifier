from __future__ import annotations

from html import escape

from codex_telegram_notifier.models import RateLimitWindow, UsageSnapshot
from codex_telegram_notifier.time_format import format_timestamp


def should_alert(
    snapshot: UsageSnapshot,
    *,
    threshold_percent: float,
    weekly_threshold_percent: float = 10.0,
) -> bool:
    return (
        snapshot.primary.window_minutes > 0
        and snapshot.primary.remaining_percent < threshold_percent
    ) or (
        snapshot.secondary is not None
        and snapshot.secondary.remaining_percent < weekly_threshold_percent
    )


def build_report(
    snapshot: UsageSnapshot,
    *,
    threshold_percent: float,
    weekly_threshold_percent: float = 10.0,
) -> str:
    status = (
        "🔴 한도 임박"
        if should_alert(
            snapshot,
            threshold_percent=threshold_percent,
            weekly_threshold_percent=weekly_threshold_percent,
        )
        else "🟢 정상"
    )
    lines = [
        "📊 코덱스 사용량 알림",
        f"🚦 상태: {status}",
        f"🧮 이번 세션 토큰: {snapshot.total_tokens:,}",
        f"🔁 마지막 턴 토큰: {snapshot.last_total_tokens:,}",
    ]
    if snapshot.plan_type:
        lines.insert(2, f"💳 요금제: {escape(snapshot.plan_type)}")
    if snapshot.primary.window_minutes > 0:
        lines.append(_format_limit_line("5시간", snapshot.primary))
        primary_reset = format_reset_line("5시간", snapshot.primary.resets_at_timestamp)
        if primary_reset is not None:
            lines.append(primary_reset)
    if snapshot.secondary is not None:
        lines.append(_format_limit_line("주간", snapshot.secondary))
        secondary_reset = format_reset_line("주간", snapshot.secondary.resets_at_timestamp)
        if secondary_reset is not None:
            lines.append(secondary_reset)
    return "\n".join(lines)


def format_reset_line(label: str, timestamp: int) -> str | None:
    if timestamp <= 0:
        return None
    return f"🔄 {label} 초기화: {format_timestamp(timestamp)}"


def format_optional_reset_block(label: str, timestamp: int) -> str:
    reset_line = format_reset_line(label, timestamp)
    if reset_line is None:
        return "\n\n"
    return f"{reset_line}\n\n"


def _format_limit_line(label: str, window: RateLimitWindow) -> str:
    icon = "📅" if label == "주간" else "⏱"
    return (
        f"<b>{icon} {label} 한도: {window.remaining_percent:.1f}% 남음 "
        f"({window.used_percent:.1f}% 사용)</b>"
    )
