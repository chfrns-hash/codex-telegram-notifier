from __future__ import annotations

import json
from pathlib import Path

from codex_notifier.usage import read_latest_usage


def _write_session(path: Path) -> None:
    event = {
        "timestamp": "2026-06-05T00:30:00.000Z",
        "type": "event_msg",
        "payload": {
            "type": "token_count",
            "info": {
                "total_token_usage": {
                    "input_tokens": 1200,
                    "cached_input_tokens": 200,
                    "output_tokens": 300,
                    "reasoning_output_tokens": 50,
                    "total_tokens": 1500,
                },
                "last_token_usage": {
                    "input_tokens": 100,
                    "cached_input_tokens": 20,
                    "output_tokens": 30,
                    "reasoning_output_tokens": 5,
                    "total_tokens": 130,
                },
                "model_context_window": 2000,
            },
            "rate_limits": {
                "limit_id": "codex",
                "primary": {
                    "used_percent": 88.0,
                    "window_minutes": 300,
                    "resets_at": 1780632000,
                },
                "secondary": {
                    "used_percent": 21.0,
                    "window_minutes": 10080,
                    "resets_at": 1780848000,
                },
                "plan_type": "pro",
            },
        },
    }
    path.write_text(json.dumps(event) + "\n", encoding="utf-8")


def test_read_latest_usage_when_session_has_token_count(tmp_path: Path) -> None:
    session = tmp_path / "rollout.jsonl"
    _write_session(session)

    snapshot = read_latest_usage([session])

    assert snapshot is not None
    assert snapshot.total_tokens == 1500
    assert snapshot.remaining_context_tokens == 500
    assert snapshot.primary.remaining_percent == 12.0
    assert snapshot.primary.resets_at_timestamp == 1780632000
    assert snapshot.secondary is not None
    assert snapshot.secondary.remaining_percent == 79.0


def test_read_latest_usage_marks_reached_primary_window_as_exhausted(
    tmp_path: Path,
) -> None:
    session = tmp_path / "rollout.jsonl"
    event = {
        "timestamp": "2026-06-05T00:30:00.000Z",
        "type": "event_msg",
        "payload": {
            "type": "token_count",
            "info": {
                "total_token_usage": {"total_tokens": 1500},
                "last_token_usage": {"total_tokens": 130},
                "model_context_window": 2000,
            },
            "rate_limits": {
                "primary": {
                    "used_percent": 0.0,
                    "window_minutes": 300,
                    "resets_at": 1780632000,
                },
                "plan_type": "pro",
                "rate_limit_reached_type": "primary",
            },
        },
    }
    session.write_text(json.dumps(event) + "\n", encoding="utf-8")

    snapshot = read_latest_usage([session])

    assert snapshot is not None
    assert snapshot.primary.used_percent == 100.0
    assert snapshot.primary.remaining_percent == 0.0
    assert snapshot.primary.resets_at_timestamp == 1780632000


def test_read_latest_usage_reuses_latest_rate_limits_when_newest_event_omits_them(
    tmp_path: Path,
) -> None:
    session = tmp_path / "rollout.jsonl"
    event_with_limits = {
        "timestamp": "2026-06-05T00:30:00.000Z",
        "type": "event_msg",
        "payload": {
            "type": "token_count",
            "info": {
                "total_token_usage": {"total_tokens": 1500},
                "last_token_usage": {"total_tokens": 130},
                "model_context_window": 2000,
            },
            "rate_limits": {
                "primary": {
                    "used_percent": 88.0,
                    "window_minutes": 300,
                    "resets_at": 1780632000,
                },
                "secondary": {
                    "used_percent": 21.0,
                    "window_minutes": 10080,
                    "resets_at": 1780848000,
                },
                "plan_type": "pro",
            },
        },
    }
    event_without_limits = {
        "timestamp": "2026-06-05T00:40:00.000Z",
        "type": "event_msg",
        "payload": {
            "type": "token_count",
            "info": {
                "total_token_usage": {"total_tokens": 1800},
                "last_token_usage": {"total_tokens": 300},
                "model_context_window": 2000,
            },
            "rate_limits": None,
        },
    }
    session.write_text(
        json.dumps(event_with_limits) + "\n" + json.dumps(event_without_limits) + "\n",
        encoding="utf-8",
    )

    snapshot = read_latest_usage([session])

    assert snapshot is not None
    assert snapshot.total_tokens == 1800
    assert snapshot.last_total_tokens == 300
    assert snapshot.primary.remaining_percent == 12.0
    assert snapshot.primary.resets_at_timestamp == 1780632000
    assert snapshot.secondary is not None
    assert snapshot.secondary.remaining_percent == 79.0
    assert snapshot.plan_type == "pro"


def test_read_latest_usage_does_not_reuse_rate_limits_from_a_different_session(
    tmp_path: Path,
) -> None:
    old_session = tmp_path / "old-rollout.jsonl"
    current_session = tmp_path / "current-rollout.jsonl"
    old_event_with_limits = {
        "timestamp": "2026-06-05T00:30:00.000Z",
        "type": "event_msg",
        "payload": {
            "type": "token_count",
            "info": {
                "total_token_usage": {"total_tokens": 1500},
                "last_token_usage": {"total_tokens": 130},
                "model_context_window": 2000,
            },
            "rate_limits": {
                "primary": {
                    "used_percent": 88.0,
                    "window_minutes": 300,
                    "resets_at": 1780632000,
                },
                "secondary": {
                    "used_percent": 21.0,
                    "window_minutes": 10080,
                    "resets_at": 1780848000,
                },
                "plan_type": "pro",
            },
        },
    }
    current_event_without_limits = {
        "timestamp": "2026-06-05T00:40:00.000Z",
        "type": "event_msg",
        "payload": {
            "type": "token_count",
            "info": {
                "total_token_usage": {"total_tokens": 1800},
                "last_token_usage": {"total_tokens": 300},
                "model_context_window": 2000,
            },
            "rate_limits": None,
        },
    }
    old_session.write_text(json.dumps(old_event_with_limits) + "\n", encoding="utf-8")
    current_session.write_text(
        json.dumps(current_event_without_limits) + "\n",
        encoding="utf-8",
    )

    snapshot = read_latest_usage([old_session, current_session])

    assert snapshot is not None
    assert snapshot.source == str(current_session)
    assert snapshot.total_tokens == 1800
    assert snapshot.primary.window_minutes == 0
    assert snapshot.primary.resets_at_timestamp == 0
    assert snapshot.secondary is None
    assert snapshot.plan_type is None


def test_read_latest_usage_reuses_latest_rate_limits_when_newest_event_has_only_plan_type(
    tmp_path: Path,
) -> None:
    session = tmp_path / "rollout.jsonl"
    event_with_limits = {
        "timestamp": "2026-06-05T00:30:00.000Z",
        "type": "event_msg",
        "payload": {
            "type": "token_count",
            "info": {
                "total_token_usage": {"total_tokens": 1500},
                "last_token_usage": {"total_tokens": 130},
                "model_context_window": 2000,
            },
            "rate_limits": {
                "primary": {
                    "used_percent": 88.0,
                    "window_minutes": 300,
                    "resets_at": 1780632000,
                },
                "secondary": {
                    "used_percent": 21.0,
                    "window_minutes": 10080,
                    "resets_at": 1780848000,
                },
                "plan_type": "pro",
            },
        },
    }
    event_with_plan_only = {
        "timestamp": "2026-06-05T00:40:00.000Z",
        "type": "event_msg",
        "payload": {
            "type": "token_count",
            "info": {
                "total_token_usage": {"total_tokens": 1800},
                "last_token_usage": {"total_tokens": 300},
                "model_context_window": 2000,
            },
            "rate_limits": {"plan_type": "pro"},
        },
    }
    session.write_text(
        json.dumps(event_with_limits) + "\n" + json.dumps(event_with_plan_only) + "\n",
        encoding="utf-8",
    )

    snapshot = read_latest_usage([session])

    assert snapshot is not None
    assert snapshot.total_tokens == 1800
    assert snapshot.last_total_tokens == 300
    assert snapshot.primary.remaining_percent == 12.0
    assert snapshot.primary.resets_at_timestamp == 1780632000
    assert snapshot.secondary is not None
    assert snapshot.secondary.remaining_percent == 79.0
    assert snapshot.plan_type == "pro"


def test_read_latest_usage_keeps_newest_full_rate_limits_at_hundred_percent(
    tmp_path: Path,
) -> None:
    session = tmp_path / "rollout.jsonl"
    event_with_limits = {
        "timestamp": "2026-06-05T00:30:00.000Z",
        "type": "event_msg",
        "payload": {
            "type": "token_count",
            "info": {
                "total_token_usage": {"total_tokens": 1500},
                "last_token_usage": {"total_tokens": 130},
                "model_context_window": 2000,
            },
            "rate_limits": {
                "primary": {
                    "used_percent": 88.0,
                    "window_minutes": 300,
                    "resets_at": 1780632000,
                },
                "plan_type": "pro",
            },
        },
    }
    event_at_limit = {
        "timestamp": "2026-06-05T00:40:00.000Z",
        "type": "event_msg",
        "payload": {
            "type": "token_count",
            "info": {
                "total_token_usage": {"total_tokens": 1800},
                "last_token_usage": {"total_tokens": 300},
                "model_context_window": 2000,
            },
            "rate_limits": {
                "primary": {
                    "used_percent": 100.0,
                    "window_minutes": 300,
                    "resets_at": 1780650000,
                },
                "plan_type": "pro",
            },
        },
    }
    session.write_text(
        json.dumps(event_with_limits) + "\n" + json.dumps(event_at_limit) + "\n",
        encoding="utf-8",
    )

    snapshot = read_latest_usage([session])

    assert snapshot is not None
    assert snapshot.primary.used_percent == 100.0
    assert snapshot.primary.remaining_percent == 0.0
    assert snapshot.primary.resets_at_timestamp == 1780650000


def test_read_latest_usage_reuses_latest_rate_limits_when_limit_placeholder_reports_zero(
    tmp_path: Path,
) -> None:
    session = tmp_path / "rollout.jsonl"
    event_with_limits = {
        "timestamp": "2026-06-05T00:30:00.000Z",
        "type": "event_msg",
        "payload": {
            "type": "token_count",
            "info": {
                "total_token_usage": {"total_tokens": 1900},
                "last_token_usage": {"total_tokens": 130},
                "model_context_window": 2000,
            },
            "rate_limits": {
                "primary": {
                    "used_percent": 93.0,
                    "window_minutes": 300,
                    "resets_at": 1780632000,
                },
                "secondary": {
                    "used_percent": 59.0,
                    "window_minutes": 10080,
                    "resets_at": 1780848000,
                },
                "plan_type": "pro",
            },
        },
    }
    event_with_limit_placeholder = {
        "timestamp": "2026-06-05T00:40:00.000Z",
        "type": "event_msg",
        "payload": {
            "type": "token_count",
            "info": {
                "total_token_usage": {"total_tokens": 2500},
                "last_token_usage": {"total_tokens": 600},
                "model_context_window": 2000,
            },
            "rate_limits": {
                "primary": {
                    "used_percent": 0.0,
                    "window_minutes": 300,
                    "resets_at": 1780650000,
                },
                "secondary": {
                    "used_percent": 60.0,
                    "window_minutes": 10080,
                    "resets_at": 1780848000,
                },
                "plan_type": "pro",
            },
        },
    }
    session.write_text(
        json.dumps(event_with_limits) + "\n" + json.dumps(event_with_limit_placeholder) + "\n",
        encoding="utf-8",
    )

    snapshot = read_latest_usage([session])

    assert snapshot is not None
    assert snapshot.total_tokens == 2500
    assert snapshot.last_total_tokens == 600
    assert snapshot.primary.remaining_percent == 7.0
    assert snapshot.primary.resets_at_timestamp == 1780632000
    assert snapshot.secondary is not None
    assert snapshot.secondary.remaining_percent == 41.0


def test_read_latest_usage_reuses_latest_rate_limits_when_placeholder_exactly_exhausts_context(
    tmp_path: Path,
) -> None:
    session = tmp_path / "rollout.jsonl"
    event_with_limits = {
        "timestamp": "2026-06-05T00:30:00.000Z",
        "type": "event_msg",
        "payload": {
            "type": "token_count",
            "info": {
                "total_token_usage": {"total_tokens": 1900},
                "last_token_usage": {"total_tokens": 130},
                "model_context_window": 2000,
            },
            "rate_limits": {
                "primary": {
                    "used_percent": 93.0,
                    "window_minutes": 300,
                    "resets_at": 1780632000,
                },
                "plan_type": "pro",
            },
        },
    }
    event_with_limit_placeholder = {
        "timestamp": "2026-06-05T00:40:00.000Z",
        "type": "event_msg",
        "payload": {
            "type": "token_count",
            "info": {
                "total_token_usage": {"total_tokens": 2000},
                "last_token_usage": {"total_tokens": 100},
                "model_context_window": 2000,
            },
            "rate_limits": {
                "primary": {
                    "used_percent": 0.0,
                    "window_minutes": 300,
                    "resets_at": 1780650000,
                },
                "plan_type": "pro",
            },
        },
    }
    session.write_text(
        json.dumps(event_with_limits) + "\n" + json.dumps(event_with_limit_placeholder) + "\n",
        encoding="utf-8",
    )

    snapshot = read_latest_usage([session])

    assert snapshot is not None
    assert snapshot.total_tokens == 2000
    assert snapshot.primary.remaining_percent == 7.0
    assert snapshot.primary.resets_at_timestamp == 1780632000


def test_read_latest_usage_when_no_token_count_returns_none(tmp_path: Path) -> None:
    session = tmp_path / "empty.jsonl"
    session.write_text('{"type":"event_msg","payload":{"type":"noop"}}\n', encoding="utf-8")

    assert read_latest_usage([session]) is None


def test_read_latest_usage_drops_primary_limit_when_reset_is_before_observation(
    tmp_path: Path,
) -> None:
    session = tmp_path / "rollout.jsonl"
    event = {
        "timestamp": "2026-06-05T23:54:00.000Z",
        "type": "event_msg",
        "payload": {
            "type": "token_count",
            "info": {
                "total_token_usage": {"total_tokens": 1500},
                "last_token_usage": {"total_tokens": 130},
                "model_context_window": 2000,
            },
            "rate_limits": {
                "primary": {
                    "used_percent": 22.0,
                    "window_minutes": 300,
                    "resets_at": 1780681959,
                },
                "secondary": {
                    "used_percent": 74.0,
                    "window_minutes": 10080,
                    "resets_at": 1781137640,
                },
                "plan_type": "pro",
            },
        },
    }
    session.write_text(json.dumps(event) + "\n", encoding="utf-8")

    snapshot = read_latest_usage([session])

    assert snapshot is not None
    assert snapshot.primary.window_minutes == 0
    assert snapshot.primary.resets_at_timestamp == 0
    assert snapshot.secondary is not None
    assert snapshot.secondary.remaining_percent == 26.0


def test_read_latest_usage_drops_reused_primary_limit_when_reset_is_before_newest_observation(
    tmp_path: Path,
) -> None:
    session = tmp_path / "rollout.jsonl"
    event_with_limits = {
        "timestamp": "2026-06-05T23:54:00.000Z",
        "type": "event_msg",
        "payload": {
            "type": "token_count",
            "info": {
                "total_token_usage": {"total_tokens": 1500},
                "last_token_usage": {"total_tokens": 130},
                "model_context_window": 2000,
            },
            "rate_limits": {
                "primary": {
                    "used_percent": 22.0,
                    "window_minutes": 300,
                    "resets_at": 1780681959,
                },
                "secondary": {
                    "used_percent": 74.0,
                    "window_minutes": 10080,
                    "resets_at": 1781137640,
                },
                "plan_type": "pro",
            },
        },
    }
    event_without_limits = {
        "timestamp": "2026-06-06T00:10:00.000Z",
        "type": "event_msg",
        "payload": {
            "type": "token_count",
            "info": {
                "total_token_usage": {"total_tokens": 1800},
                "last_token_usage": {"total_tokens": 300},
                "model_context_window": 2000,
            },
            "rate_limits": None,
        },
    }
    session.write_text(
        json.dumps(event_with_limits) + "\n" + json.dumps(event_without_limits) + "\n",
        encoding="utf-8",
    )

    snapshot = read_latest_usage([session])

    assert snapshot is not None
    assert snapshot.total_tokens == 1800
    assert snapshot.primary.window_minutes == 0
    assert snapshot.primary.resets_at_timestamp == 0
    assert snapshot.secondary is not None
    assert snapshot.secondary.remaining_percent == 26.0
    assert snapshot.plan_type == "pro"
