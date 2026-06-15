from codex_telegram_notifier.models import RateLimitWindow, UsageSnapshot
from codex_telegram_notifier.usage_freshness import (
    FRESH_USAGE_SECONDS,
    is_usage_snapshot_fresh,
    parse_observed_timestamp,
    usage_freshness,
)


def _snapshot(observed_at: str | None) -> UsageSnapshot:
    return UsageSnapshot(
        source="fixture.jsonl",
        observed_at=observed_at,
        total_tokens=100,
        last_total_tokens=10,
        model_context_window=2000,
        remaining_context_tokens=1900,
        primary=RateLimitWindow(
            name="primary",
            used_percent=5.0,
            remaining_percent=95.0,
            window_minutes=300,
            resets_at_timestamp=1780632000,
        ),
        secondary=None,
        plan_type="pro",
    )


def test_usage_snapshot_is_fresh_at_exact_cutoff() -> None:
    snapshot = _snapshot("2026-06-05T00:00:00+00:00")
    observed = parse_observed_timestamp(snapshot.observed_at)
    assert observed is not None

    freshness = usage_freshness(snapshot, now_timestamp=observed + FRESH_USAGE_SECONDS)

    assert freshness.observed_timestamp == observed
    assert freshness.age_seconds == FRESH_USAGE_SECONDS
    assert is_usage_snapshot_fresh(snapshot, now_timestamp=observed + FRESH_USAGE_SECONDS)


def test_usage_snapshot_is_stale_after_cutoff() -> None:
    snapshot = _snapshot("2026-06-05T00:00:00+00:00")
    observed = parse_observed_timestamp(snapshot.observed_at)
    assert observed is not None

    assert not is_usage_snapshot_fresh(
        snapshot,
        now_timestamp=observed + FRESH_USAGE_SECONDS + 1,
    )


def test_usage_snapshot_without_observed_at_is_stale() -> None:
    snapshot = _snapshot(None)

    freshness = usage_freshness(snapshot, now_timestamp=1780618500)

    assert freshness.observed_timestamp is None
    assert freshness.age_seconds is None
    assert not is_usage_snapshot_fresh(snapshot, now_timestamp=1780618500)


def test_usage_snapshot_with_unparseable_observed_at_is_stale() -> None:
    snapshot = _snapshot("not-a-timestamp")

    freshness = usage_freshness(snapshot, now_timestamp=1780618500)

    assert freshness.observed_timestamp is None
    assert freshness.age_seconds is None
    assert not is_usage_snapshot_fresh(snapshot, now_timestamp=1780618500)
