from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Final

from codex_telegram_notifier.models import UsageSnapshot

FRESH_USAGE_SECONDS: Final = 900


@dataclass(frozen=True, slots=True)
class UsageFreshness:
    observed_timestamp: int | None
    age_seconds: int | None

    @property
    def is_fresh(self) -> bool:
        return self.age_seconds is not None and self.age_seconds <= FRESH_USAGE_SECONDS


def usage_freshness(snapshot: UsageSnapshot, *, now_timestamp: int) -> UsageFreshness:
    observed_timestamp = parse_observed_timestamp(snapshot.observed_at)
    if observed_timestamp is None:
        return UsageFreshness(observed_timestamp=None, age_seconds=None)
    return UsageFreshness(
        observed_timestamp=observed_timestamp,
        age_seconds=now_timestamp - observed_timestamp,
    )


def is_usage_snapshot_fresh(snapshot: UsageSnapshot, *, now_timestamp: int) -> bool:
    return usage_freshness(snapshot, now_timestamp=now_timestamp).is_fresh


def parse_observed_timestamp(value: str) -> int | None:
    if value == "":
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return int(parsed.timestamp())
