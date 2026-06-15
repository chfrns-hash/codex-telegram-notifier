from dataclasses import dataclass, replace
from datetime import datetime
from typing import Literal

from codex_telegram_notifier.state import NotifierState
from codex_telegram_notifier.usage import UsageSnapshot


@dataclass(frozen=True, slots=True)
class AlertDecision:
    kind: Literal["reset"]
    message: str


@dataclass(frozen=True, slots=True)
class AlertPlan:
    decisions: tuple[AlertDecision, ...]
    next_state: NotifierState


def decide_alerts(
    snapshot: UsageSnapshot,
    *,
    current: NotifierState,
) -> AlertPlan:
    reset_at = snapshot.reset_at
    decisions: tuple[AlertDecision, ...] = ()
    next_reset_at = current.last_reset_at
    if reset_at:
        if current.last_reset_at is None:
            next_reset_at = reset_at
        elif _is_newer_reset_at(reset_at, current.last_reset_at):
            decisions = (
                AlertDecision(
                    kind="reset",
                    message=(
                        "✅ 코덱스 한도 초기화\n"
                        f"🔄 새 초기화 시간: {reset_at}"
                    ),
                ),
            )
            next_reset_at = reset_at
    next_state = replace(current, last_reset_at=next_reset_at)
    return AlertPlan(decisions=decisions, next_state=next_state)


def _is_newer_reset_at(candidate: str, current: str) -> bool:
    candidate_time = _parse_iso_datetime(candidate)
    current_time = _parse_iso_datetime(current)
    if candidate_time is None or current_time is None:
        return candidate > current
    try:
        return candidate_time > current_time
    except TypeError:
        return candidate_time.replace(tzinfo=None) > current_time.replace(tzinfo=None)


def _parse_iso_datetime(value: str) -> datetime | None:
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None
