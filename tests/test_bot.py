from __future__ import annotations

import json
from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path

from codex_telegram_notifier.bot import BotRunner, TelegramUpdate
from codex_telegram_notifier.models import RateLimitWindow, UsageSnapshot
from codex_telegram_notifier.notify import NotificationState
from codex_telegram_notifier.state import NotifierState, StateStore
from codex_telegram_notifier.telegram import TelegramClient
from codex_telegram_notifier.usage import read_latest_usage


@dataclass(slots=True)
class FakeGateway:
    updates: list[TelegramUpdate]
    sent: list[tuple[str, str]] = field(default_factory=list)

    def get_updates(self, *, offset: int | None, timeout_seconds: int) -> list[TelegramUpdate]:
        return self.updates

    def send_message(self, text: str | None = None, *, chat_id: str | None = None) -> None:
        if chat_id is None or text is None:
            raise AssertionError("chat_id and text are required")
        self.sent.append((chat_id, text))


@dataclass(slots=True)
class FailingUpdatesGateway:
    sent: list[tuple[str, str]] = field(default_factory=list)

    def get_updates(self, *, offset: int | None, timeout_seconds: int) -> list[TelegramUpdate]:
        raise RuntimeError("getUpdates failed")

    def send_message(self, text: str | None = None, *, chat_id: str | None = None) -> None:
        if chat_id is None or text is None:
            raise AssertionError("chat_id and text are required")
        self.sent.append((chat_id, text))


@dataclass(slots=True)
class FailingSendGateway:
    updates: list[TelegramUpdate]
    failures_remaining: int
    sent: list[tuple[str, str]] = field(default_factory=list)

    def get_updates(self, *, offset: int | None, timeout_seconds: int) -> list[TelegramUpdate]:
        return self.updates

    def send_message(self, text: str | None = None, *, chat_id: str | None = None) -> None:
        if chat_id is None or text is None:
            raise AssertionError("chat_id and text are required")
        if self.failures_remaining > 0:
            self.failures_remaining -= 1
            raise RuntimeError("sendMessage failed")
        self.sent.append((chat_id, text))


BEFORE_PRIMARY_RESET = 1780631999
AT_PRIMARY_RESET = 1780632000
FRESH_SNAPSHOT_TIME = 1780619500


def _snapshot() -> UsageSnapshot:
    return UsageSnapshot(
        source="fixture.jsonl",
        observed_at="2026-06-05T00:30:00.000Z",
        total_tokens=1900,
        last_total_tokens=100,
        model_context_window=2000,
        remaining_context_tokens=100,
        primary=RateLimitWindow(
            name="primary",
            used_percent=96.0,
            remaining_percent=4.0,
            window_minutes=300,
            resets_at_timestamp=1780632000,
        ),
        secondary=RateLimitWindow(
            name="secondary",
            used_percent=21.0,
            remaining_percent=79.0,
            window_minutes=10080,
            resets_at_timestamp=1780848000,
        ),
        plan_type="pro",
    )


def _read_snapshot() -> UsageSnapshot:
    return _snapshot()


def _reset_snapshot() -> UsageSnapshot:
    return UsageSnapshot(
        source="fixture.jsonl",
        observed_at="2026-06-05T05:01:00.000Z",
        total_tokens=100,
        last_total_tokens=100,
        model_context_window=2000,
        remaining_context_tokens=1900,
        primary=RateLimitWindow(
            name="primary",
            used_percent=1.0,
            remaining_percent=99.0,
            window_minutes=300,
            resets_at_timestamp=1780650000,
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


def _post_reset_placeholder_snapshot() -> UsageSnapshot:
    return UsageSnapshot(
        source="fixture.jsonl",
        observed_at="2026-06-05T05:01:00.000Z",
        total_tokens=100,
        last_total_tokens=100,
        model_context_window=2000,
        remaining_context_tokens=1900,
        primary=RateLimitWindow(
            name="primary",
            used_percent=0.0,
            remaining_percent=100.0,
            window_minutes=0,
            resets_at_timestamp=0,
        ),
        secondary=None,
        plan_type="pro",
    )


def _combined_due_snapshot() -> UsageSnapshot:
    return UsageSnapshot(
        source="fixture.jsonl",
        observed_at="2026-06-05T05:01:00.000Z",
        total_tokens=1950,
        last_total_tokens=50,
        model_context_window=2000,
        remaining_context_tokens=50,
        primary=RateLimitWindow(
            name="primary",
            used_percent=97.0,
            remaining_percent=3.0,
            window_minutes=300,
            resets_at_timestamp=1780650000,
        ),
        secondary=RateLimitWindow(
            name="secondary",
            used_percent=92.0,
            remaining_percent=8.0,
            window_minutes=10080,
            resets_at_timestamp=1780934400,
        ),
        plan_type="pro",
    )


def _stale_threshold_snapshot() -> UsageSnapshot:
    return UsageSnapshot(
        source="stale.jsonl",
        observed_at="2026-06-05T03:40:00.000Z",
        total_tokens=1900,
        last_total_tokens=100,
        model_context_window=2000,
        remaining_context_tokens=100,
        primary=RateLimitWindow(
            name="primary",
            used_percent=96.0,
            remaining_percent=4.0,
            window_minutes=300,
            resets_at_timestamp=1780632000,
        ),
        secondary=RateLimitWindow(
            name="secondary",
            used_percent=21.0,
            remaining_percent=79.0,
            window_minutes=10080,
            resets_at_timestamp=1780848000,
        ),
        plan_type="pro",
    )


def test_bot_runner_replies_with_usage_report_when_usage_command_is_received() -> None:
    gateway = FakeGateway(
        updates=[
            TelegramUpdate(
                update_id=10,
                chat_id="123",
                text="/usage",
            )
        ]
    )
    runner = BotRunner(
        gateway=gateway,
        allowed_chat_id="123",
        usage_reader=_read_snapshot,
        threshold_percent=10.0,
        now=lambda: FRESH_SNAPSHOT_TIME,
    )

    runner.poll_once(offset=None)

    assert gateway.sent == [
        (
            "123",
            "📊 코덱스 사용량 알림\n"
            "🚦 상태: 🔴 한도 임박\n"
            "💳 요금제: pro\n"
            "🧮 이번 세션 토큰: 1,900\n"
            "🔁 마지막 턴 토큰: 100\n"
            "<b>⏱ 5시간 한도: 4.0% 남음 (96.0% 사용)</b>\n"
            "🔄 5시간 초기화: 06/05 13:00\n"
            "<b>📅 주간 한도: 79.0% 남음 (21.0% 사용)</b>\n"
            "🔄 주간 초기화: 06/08 01:00",
        )
    ]


def test_bot_runner_ignores_commands_when_no_allowed_chat_is_configured() -> None:
    gateway = FakeGateway(
        updates=[
            TelegramUpdate(
                update_id=11,
                chat_id="999",
                text="/status",
            )
        ]
    )
    runner = BotRunner(
        gateway=gateway,
        allowed_chat_id=None,
        usage_reader=_read_snapshot,
        threshold_percent=10.0,
    )

    runner.poll_once(offset=None)

    assert gateway.sent == []


def test_bot_runner_uses_single_snapshot_for_multiple_usage_messages() -> None:
    gateway = FakeGateway(
        updates=[
            TelegramUpdate(update_id=20, chat_id="123", text="/usage"),
            TelegramUpdate(update_id=21, chat_id="123", text="/usage"),
        ]
    )
    second_snapshot = UsageSnapshot(
        source="fixture.jsonl",
        observed_at="2026-06-05T00:31:00.000Z",
        total_tokens=1950,
        last_total_tokens=50,
        model_context_window=2000,
        remaining_context_tokens=50,
        primary=RateLimitWindow(
            name="primary",
            used_percent=97.0,
            remaining_percent=3.0,
            window_minutes=300,
            resets_at_timestamp=1780632000,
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
    snapshots = [
        _snapshot(),
        second_snapshot,
    ]

    def read_next_snapshot() -> UsageSnapshot:
        return snapshots.pop(0)

    runner = BotRunner(
        gateway=gateway,
        allowed_chat_id="123",
        usage_reader=read_next_snapshot,
        threshold_percent=10.0,
    )

    runner.poll_once(offset=None)

    assert "컨텍스트 잔여:" not in gateway.sent[0][1]
    assert "컨텍스트 잔여:" not in gateway.sent[1][1]
    assert gateway.sent[0][1] == gateway.sent[1][1]
    assert snapshots == [second_snapshot]


def test_bot_runner_sends_five_hour_threshold_alert_to_allowed_chat_once() -> None:
    gateway = FakeGateway(
        updates=[
            TelegramUpdate(
                update_id=30,
                chat_id="123",
                text="/status",
            )
        ]
    )
    runner = BotRunner(
        gateway=gateway,
        allowed_chat_id="123",
        usage_reader=_read_snapshot,
        threshold_percent=20.0,
        weekly_threshold_percent=10.0,
        alerts_enabled=True,
        now=lambda: FRESH_SNAPSHOT_TIME,
    )

    runner.poll_once(offset=None)
    gateway.updates = []
    runner.poll_once(offset=31)

    assert "🚨 코덱스 5시간 한도 알림" in gateway.sent[0][1]
    assert "⚠️ 5시간 한도 잔여: 4.0% (20.0% 미만)" in gateway.sent[0][1]
    assert gateway.sent[1] == ("123", "✅ 코덱스 알림 서비스가 실행 중입니다.")
    assert len(gateway.sent) == 2


def test_bot_runner_sends_threshold_alert_before_get_updates_can_fail() -> None:
    gateway = FailingUpdatesGateway()
    runner = BotRunner(
        gateway=gateway,
        allowed_chat_id=None,
        usage_reader=_read_snapshot,
        threshold_percent=25.0,
        weekly_threshold_percent=10.0,
        alerts_enabled=True,
        alert_chat_id="123",
        now=lambda: FRESH_SNAPSHOT_TIME,
    )

    with suppress(RuntimeError):
        runner.poll_once(offset=None)

    assert len(gateway.sent) == 1
    assert gateway.sent[0][0] == "123"
    assert "🚨 코덱스 5시간 한도 알림" in gateway.sent[0][1]


def test_bot_runner_sends_reset_alert_when_window_changes_once(tmp_path: Path) -> None:
    gateway = FakeGateway(updates=[])
    current_snapshot = [_snapshot()]
    state_store = StateStore(tmp_path / "state.json")

    def read_current_snapshot() -> UsageSnapshot:
        return current_snapshot[0]

    runner = BotRunner(
        gateway=gateway,
        allowed_chat_id=None,
        usage_reader=read_current_snapshot,
        threshold_percent=1.0,
        weekly_threshold_percent=1.0,
        alerts_enabled=True,
        alert_chat_id="123",
        state_store=state_store,
        now=lambda: BEFORE_PRIMARY_RESET,
    )

    runner.poll_once(offset=None)
    current_snapshot[0] = _reset_snapshot()
    runner.poll_once(offset=None)
    runner.poll_once(offset=None)

    assert len(gateway.sent) == 1
    assert gateway.sent[0][0] == "123"
    assert "✅ 코덱스 5시간 한도 초기화" in gateway.sent[0][1]
    assert "🔄 다음 5시간 초기화: 06/05 18:00" in gateway.sent[0][1]
    persisted = state_store.read()
    assert persisted.reset_notified == ("primary:1780632000",)
    assert persisted.observed_reset_windows == (
        "primary:1780650000",
        "secondary:1780848000",
    )


def test_bot_runner_sends_reset_alert_when_known_deadline_is_reached(
    tmp_path: Path,
) -> None:
    gateway = FakeGateway(updates=[])
    current_time = [BEFORE_PRIMARY_RESET]
    current_snapshot = [_snapshot()]
    state_store = StateStore(tmp_path / "state.json")
    runner = BotRunner(
        gateway=gateway,
        allowed_chat_id=None,
        usage_reader=lambda: current_snapshot[0],
        threshold_percent=1.0,
        weekly_threshold_percent=1.0,
        alerts_enabled=True,
        alert_chat_id="123",
        state_store=state_store,
        now=lambda: current_time[0],
    )

    runner.poll_once(offset=None)
    current_time[0] = AT_PRIMARY_RESET
    runner.poll_once(offset=None)
    runner.poll_once(offset=None)
    current_snapshot[0] = _reset_snapshot()
    runner.poll_once(offset=None)

    assert len(gateway.sent) == 1
    assert "✅ 코덱스 5시간 한도 초기화" in gateway.sent[0][1]
    assert "🔄 5시간 초기화: 06/05 13:00" in gateway.sent[0][1]
    persisted = state_store.read()
    assert persisted.reset_notified == ("primary:1780632000",)
    assert persisted.observed_reset_windows == (
        "primary:1780650000",
        "secondary:1780848000",
    )


def test_bot_runner_observes_reset_deadlines_without_alert_chat(
    tmp_path: Path,
) -> None:
    gateway = FakeGateway(updates=[])
    state_store = StateStore(tmp_path / "state.json")
    runner = BotRunner(
        gateway=gateway,
        allowed_chat_id=None,
        usage_reader=_snapshot,
        threshold_percent=1.0,
        weekly_threshold_percent=1.0,
        alerts_enabled=True,
        alert_chat_id=None,
        state_store=state_store,
        now=lambda: BEFORE_PRIMARY_RESET,
    )

    runner.poll_once(offset=None)

    assert gateway.sent == []
    persisted = state_store.read()
    assert persisted.reset_notified == ()
    assert persisted.threshold_notified == ()
    assert persisted.observed_reset_windows == (
        "primary:1780632000",
        "secondary:1780848000",
    )


def test_bot_runner_sends_reset_alert_for_observed_deadline_without_snapshot_timestamp(
    tmp_path: Path,
) -> None:
    gateway = FakeGateway(updates=[])
    state_store = StateStore(tmp_path / "state.json")
    state_store.write(
        NotifierState(
            alert_chat_id="123",
            reset_notified=(),
            threshold_notified=(),
            observed_reset_windows=("primary:1780632000",),
        )
    )
    runner = BotRunner(
        gateway=gateway,
        allowed_chat_id=None,
        usage_reader=_post_reset_placeholder_snapshot,
        threshold_percent=1.0,
        weekly_threshold_percent=1.0,
        alerts_enabled=True,
        alert_chat_id="123",
        notification_state=NotificationState(observed_reset_windows={"primary:1780632000"}),
        state_store=state_store,
        now=lambda: AT_PRIMARY_RESET,
    )

    runner.poll_once(offset=None)
    runner.poll_once(offset=None)

    assert len(gateway.sent) == 1
    assert "✅ 코덱스 5시간 한도 초기화" in gateway.sent[0][1]
    assert "🔄 5시간 초기화: 06/05 13:00" in gateway.sent[0][1]
    persisted = state_store.read()
    assert persisted.reset_notified == ("primary:1780632000",)
    assert persisted.observed_reset_windows == ("primary:1780632000",)


def test_bot_runner_retries_observed_deadline_reset_after_send_failure(
    tmp_path: Path,
) -> None:
    gateway = FailingSendGateway(updates=[], failures_remaining=1)
    state_store = StateStore(tmp_path / "state.json")
    state_store.write(
        NotifierState(
            alert_chat_id="123",
            reset_notified=(),
            threshold_notified=(),
            observed_reset_windows=("primary:1780632000",),
        )
    )
    runner = BotRunner(
        gateway=gateway,
        allowed_chat_id=None,
        usage_reader=_post_reset_placeholder_snapshot,
        threshold_percent=1.0,
        weekly_threshold_percent=1.0,
        alerts_enabled=True,
        alert_chat_id="123",
        notification_state=NotificationState(observed_reset_windows={"primary:1780632000"}),
        state_store=state_store,
        now=lambda: AT_PRIMARY_RESET,
    )

    with suppress(RuntimeError):
        runner.poll_once(offset=None)

    failed_state = state_store.read()
    assert gateway.sent == []
    assert failed_state.reset_notified == ()
    assert failed_state.observed_reset_windows == ("primary:1780632000",)

    runner.poll_once(offset=None)
    runner.poll_once(offset=None)

    assert len(gateway.sent) == 1
    assert "✅ 코덱스 5시간 한도 초기화" in gateway.sent[0][1]
    persisted = state_store.read()
    assert persisted.reset_notified == ("primary:1780632000",)
    assert persisted.observed_reset_windows == ("primary:1780632000",)


def test_bot_runner_does_not_resend_legacy_already_notified_reset(
    tmp_path: Path,
) -> None:
    gateway = FakeGateway(updates=[])
    state_path = tmp_path / "state.json"
    state_path.write_text(
        json.dumps(
            {
                "alert_chat_id": "123",
                "last_reset_at": None,
                "reset_notified": ["primary:1780632000"],
                "threshold_notified": [],
            }
        ),
        encoding="utf-8",
    )
    state_store = StateStore(state_path)
    persisted_state = state_store.read()
    runner = BotRunner(
        gateway=gateway,
        allowed_chat_id=None,
        usage_reader=lambda: None,
        threshold_percent=1.0,
        weekly_threshold_percent=1.0,
        alerts_enabled=True,
        alert_chat_id="123",
        notification_state=NotificationState(
            reset_notified=set(persisted_state.reset_notified),
            threshold_notified=set(persisted_state.threshold_notified),
            observed_reset_windows=set(persisted_state.observed_reset_windows),
        ),
        state_store=state_store,
        now=lambda: AT_PRIMARY_RESET,
    )

    runner.poll_once(offset=None)

    assert gateway.sent == []
    assert persisted_state.reset_notified == ("primary:1780632000",)
    assert persisted_state.observed_reset_windows == ("primary:1780632000",)


def test_bot_runner_sends_single_aggregate_alert_for_combined_conditions(
    tmp_path: Path,
) -> None:
    gateway = FakeGateway(updates=[])
    state_store = StateStore(tmp_path / "state.json")
    old_reset_keys = ("primary:1780632000", "secondary:1780848000")
    state_store.write(
        NotifierState(
            alert_chat_id="123",
            reset_notified=(),
            threshold_notified=(),
            observed_reset_windows=old_reset_keys,
        ),
    )
    runner = BotRunner(
        gateway=gateway,
        allowed_chat_id=None,
        usage_reader=_combined_due_snapshot,
        threshold_percent=20.0,
        weekly_threshold_percent=10.0,
        alerts_enabled=True,
        alert_chat_id="123",
        notification_state=NotificationState(observed_reset_windows=set(old_reset_keys)),
        state_store=state_store,
        now=lambda: BEFORE_PRIMARY_RESET,
    )

    runner.poll_once(offset=None)
    runner.poll_once(offset=None)

    assert len(gateway.sent) == 1
    assert gateway.sent[0][0] == "123"
    message = gateway.sent[0][1]
    assert message.count("📊 코덱스 사용량 알림") == 1
    assert "✅ 코덱스 5시간 한도 초기화" in message
    assert "✅ 코덱스 주간 한도 초기화" in message
    assert "🚨 코덱스 5시간 한도 알림" in message
    assert "🚨 코덱스 주간 한도 알림" in message
    persisted = state_store.read()
    assert persisted.reset_notified == old_reset_keys
    assert persisted.observed_reset_windows == ("primary:1780650000", "secondary:1780934400")
    assert persisted.threshold_notified == (
        "primary-threshold:1780650000",
        "secondary-threshold:1780934400",
    )


def test_bot_runner_retries_aggregate_alert_after_send_failure_without_persisting(
    tmp_path: Path,
) -> None:
    gateway = FailingSendGateway(updates=[], failures_remaining=1)
    state_store = StateStore(tmp_path / "state.json")
    old_reset_keys = ("primary:1780632000", "secondary:1780848000")
    state_store.write(
        NotifierState(
            alert_chat_id="123",
            reset_notified=(),
            threshold_notified=(),
            observed_reset_windows=old_reset_keys,
        ),
    )
    runner = BotRunner(
        gateway=gateway,
        allowed_chat_id=None,
        usage_reader=_combined_due_snapshot,
        threshold_percent=20.0,
        weekly_threshold_percent=10.0,
        alerts_enabled=True,
        alert_chat_id="123",
        notification_state=NotificationState(observed_reset_windows=set(old_reset_keys)),
        state_store=state_store,
        now=lambda: BEFORE_PRIMARY_RESET,
    )

    with suppress(RuntimeError):
        runner.poll_once(offset=None)

    assert gateway.sent == []
    failed_state = state_store.read()
    assert failed_state.reset_notified == ()
    assert failed_state.observed_reset_windows == old_reset_keys
    assert failed_state.threshold_notified == ()

    runner.poll_once(offset=None)

    assert len(gateway.sent) == 1
    assert "📣 코덱스 사용량 알림" in gateway.sent[0][1]
    persisted = state_store.read()
    assert persisted.reset_notified == old_reset_keys
    assert persisted.observed_reset_windows == ("primary:1780650000", "secondary:1780934400")
    assert persisted.threshold_notified == (
        "primary-threshold:1780650000",
        "secondary-threshold:1780934400",
    )


def test_bot_runner_sends_persisted_resets_without_snapshot() -> None:
    gateway = FakeGateway(updates=[])
    runner = BotRunner(
        gateway=gateway,
        allowed_chat_id=None,
        usage_reader=lambda: None,
        threshold_percent=20.0,
        weekly_threshold_percent=10.0,
        alerts_enabled=True,
        alert_chat_id="123",
        notification_state=NotificationState(
            observed_reset_windows={"primary:1780632000", "secondary:1780848000"},
        ),
        now=lambda: 1780848000,
    )

    runner.poll_once(offset=None)

    assert len(gateway.sent) == 1
    assert gateway.sent[0][0] == "123"
    message = gateway.sent[0][1]
    assert "✅ 코덱스 5시간 한도 초기화" in message
    assert "✅ 코덱스 주간 한도 초기화" in message
    assert "이번 세션 토큰" not in message
    assert "마지막 턴 토큰" not in message


def test_bot_runner_suppresses_threshold_for_stale_snapshot() -> None:
    gateway = FakeGateway(updates=[])
    notification_state = NotificationState()
    runner = BotRunner(
        gateway=gateway,
        allowed_chat_id=None,
        usage_reader=_stale_threshold_snapshot,
        threshold_percent=20.0,
        weekly_threshold_percent=10.0,
        alerts_enabled=True,
        alert_chat_id="123",
        notification_state=notification_state,
        now=lambda: 1780631900,
    )

    runner.poll_once(offset=None)

    assert gateway.sent == []
    assert notification_state.threshold_notified == set()


def test_bot_runner_retries_reset_alert_after_send_failure(tmp_path: Path) -> None:
    gateway = FailingSendGateway(updates=[], failures_remaining=1)
    current_snapshot = [_snapshot()]
    state_store = StateStore(tmp_path / "state.json")

    def read_current_snapshot() -> UsageSnapshot:
        return current_snapshot[0]

    runner = BotRunner(
        gateway=gateway,
        allowed_chat_id=None,
        usage_reader=read_current_snapshot,
        threshold_percent=1.0,
        weekly_threshold_percent=1.0,
        alerts_enabled=True,
        alert_chat_id="123",
        state_store=state_store,
        now=lambda: BEFORE_PRIMARY_RESET,
    )
    runner.poll_once(offset=None)
    current_snapshot[0] = _reset_snapshot()

    with suppress(RuntimeError):
        runner.poll_once(offset=None)
    runner.poll_once(offset=None)

    assert len(gateway.sent) == 1
    assert "✅ 코덱스 5시간 한도 초기화" in gateway.sent[0][1]


def test_bot_runner_retries_threshold_alert_after_send_failure() -> None:
    gateway = FailingSendGateway(updates=[], failures_remaining=1)
    runner = BotRunner(
        gateway=gateway,
        allowed_chat_id=None,
        usage_reader=_read_snapshot,
        threshold_percent=20.0,
        weekly_threshold_percent=10.0,
        alerts_enabled=True,
        alert_chat_id="123",
        now=lambda: FRESH_SNAPSHOT_TIME,
    )

    with suppress(RuntimeError):
        runner.poll_once(offset=None)
    runner.poll_once(offset=None)

    assert len(gateway.sent) == 1
    assert "🚨 코덱스 5시간 한도 알림" in gateway.sent[0][1]


def test_bot_runner_usage_reuses_prior_limits_when_latest_event_has_only_plan_type(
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
    gateway = FakeGateway(updates=[TelegramUpdate(update_id=40, chat_id="123", text="/usage")])
    runner = BotRunner(
        gateway=gateway,
        allowed_chat_id="123",
        usage_reader=lambda: read_latest_usage([session]),
        threshold_percent=20.0,
        weekly_threshold_percent=10.0,
    )

    runner.poll_once(offset=None)

    assert len(gateway.sent) == 1
    assert "<b>⏱ 5시간 한도: 12.0% 남음 (88.0% 사용)</b>" in gateway.sent[0][1]
    assert "<b>📅 주간 한도: 79.0% 남음 (21.0% 사용)</b>" in gateway.sent[0][1]
    assert "<b>⏱ 5시간 한도: 100.0% 남음 (0.0% 사용)</b>" not in gateway.sent[0][1]


def test_bot_usage_text_warns_when_snapshot_is_stale() -> None:
    gateway = FakeGateway(updates=[TelegramUpdate(update_id=50, chat_id="123", text="/usage")])
    runner = BotRunner(
        gateway=gateway,
        allowed_chat_id="123",
        usage_reader=_stale_threshold_snapshot,
        threshold_percent=20.0,
        weekly_threshold_percent=10.0,
        now=lambda: 1780631900,
    )

    runner.poll_once(offset=None)

    assert len(gateway.sent) == 1
    message = gateway.sent[0][1]
    assert "stale.jsonl" not in message
    assert "2026-06-05T03:40:00.000Z" not in message
    assert "⚠️" in message
    assert "15분" in message


def test_telegram_client_parses_updates_from_bot_api() -> None:
    payload = {
        "ok": True,
        "result": [
            {
                "update_id": 5,
                "message": {
                    "chat": {"id": 777},
                    "text": "/status",
                },
            }
        ],
    }

    updates = TelegramClient.parse_updates(payload)

    assert updates == [TelegramUpdate(update_id=5, chat_id="777", text="/status")]
