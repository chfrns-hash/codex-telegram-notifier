from pathlib import Path

from codex_telegram_notifier.alerts import AlertDecision, decide_alerts
from codex_telegram_notifier.state import StateStore
from codex_telegram_notifier.usage import UsageSnapshot


def _decide_and_commit(snapshot: UsageSnapshot, state: StateStore) -> tuple[AlertDecision, ...]:
    plan = decide_alerts(snapshot, current=state.read())
    state.write(plan.next_state)
    return plan.decisions


def test_decide_alerts_sends_reset_notice_when_reset_window_changes(
    tmp_path: Path,
) -> None:
    # Given
    state = StateStore(tmp_path / "state.json")
    old_snapshot = UsageSnapshot(
        used_tokens=9500,
        remaining_tokens=500,
        token_limit=10000,
        initialized_at="2026-06-05T09:00:00+09:00",
        reset_at="2026-06-05T14:00:00+09:00",
        source="fixture",
    )
    new_snapshot = UsageSnapshot(
        used_tokens=100,
        remaining_tokens=9900,
        token_limit=10000,
        initialized_at="2026-06-05T14:00:00+09:00",
        reset_at="2026-06-05T19:00:00+09:00",
        source="fixture",
    )
    _ = _decide_and_commit(old_snapshot, state)

    # When
    decisions = _decide_and_commit(new_snapshot, state)

    # Then
    assert decisions == (
        AlertDecision(
            kind="reset",
            message=(
                "✅ 코덱스 한도 초기화\n"
                "🔄 새 초기화 시간: 2026-06-05T19:00:00+09:00"
            ),
        ),
    )
    assert "📁 출처:" not in decisions[0].message
    assert new_snapshot.source not in decisions[0].message


def test_decide_alerts_ignores_stale_reset_window_after_newer_window_was_seen(
    tmp_path: Path,
) -> None:
    # Given
    state = StateStore(tmp_path / "state.json")
    old_snapshot = UsageSnapshot(
        used_tokens=9500,
        remaining_tokens=500,
        token_limit=10000,
        initialized_at="2026-06-05T09:00:00+09:00",
        reset_at="2026-06-05T14:00:00+09:00",
        source="fixture",
    )
    new_snapshot = UsageSnapshot(
        used_tokens=100,
        remaining_tokens=9900,
        token_limit=10000,
        initialized_at="2026-06-05T14:00:00+09:00",
        reset_at="2026-06-05T19:00:00+09:00",
        source="fixture",
    )

    # When
    baseline = _decide_and_commit(old_snapshot, state)
    first_new_window = _decide_and_commit(new_snapshot, state)
    stale_old_window = _decide_and_commit(old_snapshot, state)
    repeated_new_window = _decide_and_commit(new_snapshot, state)

    # Then
    assert baseline == ()
    assert len(first_new_window) == 1
    assert stale_old_window == ()
    assert repeated_new_window == ()


def test_decide_alerts_compares_mixed_timezone_reset_values_without_crashing(
    tmp_path: Path,
) -> None:
    # Given
    state = StateStore(tmp_path / "state.json")
    old_snapshot = UsageSnapshot(
        used_tokens=9500,
        remaining_tokens=500,
        token_limit=10000,
        initialized_at="2026-06-05T09:00:00",
        reset_at="2026-06-05T14:00:00",
        source="fixture",
    )
    new_snapshot = UsageSnapshot(
        used_tokens=100,
        remaining_tokens=9900,
        token_limit=10000,
        initialized_at="2026-06-05T14:00:00+09:00",
        reset_at="2026-06-05T19:00:00+09:00",
        source="fixture",
    )
    _ = _decide_and_commit(old_snapshot, state)

    # When
    decisions = _decide_and_commit(new_snapshot, state)

    # Then
    assert len(decisions) == 1
