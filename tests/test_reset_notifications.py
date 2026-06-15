from codex_telegram_notifier.models import RateLimitWindow, UsageSnapshot
from codex_telegram_notifier.notify import NotificationState, due_window_reset_notifications


def _snapshot(*, primary_reset: int, primary_remaining: float) -> UsageSnapshot:
    primary_used = 100.0 - primary_remaining
    return UsageSnapshot(
        source="fixture.jsonl",
        observed_at="2026-06-05T05:01:00.000Z",
        total_tokens=100,
        last_total_tokens=100,
        model_context_window=2000,
        remaining_context_tokens=1900,
        primary=RateLimitWindow(
            name="primary",
            used_percent=primary_used,
            remaining_percent=primary_remaining,
            window_minutes=300,
            resets_at_timestamp=primary_reset,
        ),
        secondary=RateLimitWindow(
            name="secondary",
            used_percent=22.0,
            remaining_percent=78.0,
            window_minutes=10080,
            resets_at_timestamp=1780848000,
        ),
        plan_type="pro",
    )


def test_due_window_reset_notifications_ignore_older_primary_window_after_roll_forward() -> None:
    # Given
    state = NotificationState()
    old_snapshot = _snapshot(primary_reset=1780632000, primary_remaining=4.0)
    new_snapshot = _snapshot(primary_reset=1780650000, primary_remaining=99.0)
    _ = due_window_reset_notifications(
        old_snapshot,
        primary_threshold_percent=20.0,
        weekly_threshold_percent=10.0,
        state=state,
    )
    _ = due_window_reset_notifications(
        new_snapshot,
        primary_threshold_percent=20.0,
        weekly_threshold_percent=10.0,
        state=state,
    )

    # When
    stale_notices = due_window_reset_notifications(
        old_snapshot,
        primary_threshold_percent=20.0,
        weekly_threshold_percent=10.0,
        state=state,
    )
    repeated_notices = due_window_reset_notifications(
        new_snapshot,
        primary_threshold_percent=20.0,
        weekly_threshold_percent=10.0,
        state=state,
    )

    # Then
    assert stale_notices == []
    assert repeated_notices == []
    assert state.reset_notified == {"primary:1780632000"}
    assert state.observed_reset_windows == {"primary:1780650000", "secondary:1780848000"}
