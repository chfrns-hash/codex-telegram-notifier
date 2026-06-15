from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import ClassVar

from codex_notifier.models import RateLimitWindow, UsageSnapshot
from codex_notifier.notify import (
    NotificationState,
    ThresholdNotification,
    UsageAlertNotifications,
    WindowResetNotification,
    build_report,
    build_usage_alert_message,
    due_reset_notifications,
    due_threshold_notifications,
    due_usage_notifications,
    due_window_reset_notifications,
    mark_threshold_notified,
    mark_window_reset_notified,
    should_alert,
    threshold_notifications,
    window_reset_notifications,
)
from codex_notifier.telegram import TelegramClient


class CaptureHandler(BaseHTTPRequestHandler):
    requests: ClassVar[list[tuple[str, dict[str, str | int]]]] = []

    def do_POST(self) -> None:
        length = int(self.headers.get("content-length", "0"))
        body = self.rfile.read(length).decode("utf-8")
        payload = json.loads(body)
        self.__class__.requests.append((self.path, payload))
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.end_headers()
        if self.path.endswith("/getUpdates"):
            response = {"ok": True, "result": [{"update_id": 7, "message": {"chat": {"id": 555}}}]}
        else:
            response = {"ok": True, "result": {"message_id": 1}}
        self.wfile.write(json.dumps(response).encode("utf-8"))

    def log_message(self, format: str, *args: str) -> None:
        return


def _snapshot() -> UsageSnapshot:
    return UsageSnapshot(
        source="fixture.jsonl",
        observed_at="2026-06-05T00:30:00.000Z",
        total_tokens=1500,
        last_total_tokens=130,
        model_context_window=2000,
        remaining_context_tokens=500,
        primary=RateLimitWindow(
            name="primary",
            used_percent=88.0,
            remaining_percent=12.0,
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


def test_legacy_notify_wrapper_exports_public_notification_api() -> None:
    assert NotificationState is not None
    assert ThresholdNotification is not None
    assert UsageAlertNotifications is not None
    assert WindowResetNotification is not None
    assert callable(mark_threshold_notified)
    assert callable(mark_window_reset_notified)
    assert callable(threshold_notifications)
    assert callable(window_reset_notifications)


def test_build_report_when_usage_below_threshold_includes_alert() -> None:
    report = build_report(_snapshot(), threshold_percent=20.0)

    assert "📊 코덱스 사용량 알림" in report
    assert "🚦 상태: 🔴 한도 임박" in report
    assert "🧮 이번 세션 토큰: 1,500" in report
    assert "<b>⏱ 5시간 한도: 12.0% 남음 (88.0% 사용)</b>" in report
    assert "🔄 5시간 초기화: 06/05 13:00" in report
    assert "<b>📅 주간 한도: 79.0% 남음 (21.0% 사용)</b>" in report
    assert "🔄 주간 초기화: 06/08 01:00" in report
    assert "컨텍스트 잔여:" not in report


def test_build_report_omits_optional_unknown_fields_when_rate_limit_data_is_partial() -> None:
    snapshot = UsageSnapshot(
        source="fixture.jsonl",
        observed_at="2026-06-05T00:30:00.000Z",
        total_tokens=1500,
        last_total_tokens=130,
        model_context_window=2000,
        remaining_context_tokens=500,
        primary=RateLimitWindow(
            name="primary",
            used_percent=88.0,
            remaining_percent=12.0,
            window_minutes=300,
            resets_at_timestamp=0,
        ),
        secondary=None,
        plan_type=None,
    )

    report = build_report(snapshot, threshold_percent=20.0)

    assert "📊 코덱스 사용량 알림" in report
    assert "💳 요금제:" not in report
    assert "<b>📅 주간 한도:" not in report
    assert "5시간 초기화:" not in report
    assert "주간 초기화:" not in report
    assert "알 수 없음" not in report
    assert "데이터 없음" not in report


def test_build_report_omits_five_hour_limit_when_primary_rate_limit_is_missing() -> None:
    snapshot = UsageSnapshot(
        source="fixture.jsonl",
        observed_at="2026-06-05T23:54:00.000Z",
        total_tokens=1500,
        last_total_tokens=130,
        model_context_window=2000,
        remaining_context_tokens=500,
        primary=RateLimitWindow(
            name="primary",
            used_percent=0.0,
            remaining_percent=100.0,
            window_minutes=0,
            resets_at_timestamp=0,
        ),
        secondary=RateLimitWindow(
            name="secondary",
            used_percent=74.0,
            remaining_percent=26.0,
            window_minutes=10080,
            resets_at_timestamp=1781137640,
        ),
        plan_type="pro",
    )

    report = build_report(snapshot, threshold_percent=20.0)

    assert "<b>⏱ 5시간 한도:" not in report
    assert "🔄 5시간 초기화:" not in report
    assert "<b>📅 주간 한도: 26.0% 남음 (74.0% 사용)</b>" in report


def test_should_alert_when_five_hour_or_weekly_percent_is_low() -> None:
    assert should_alert(_snapshot(), threshold_percent=20.0) is True


def test_should_alert_ignores_remaining_context_tokens() -> None:
    snapshot = UsageSnapshot(
        source="fixture.jsonl",
        observed_at="2026-06-05T00:30:00.000Z",
        total_tokens=2000,
        last_total_tokens=130,
        model_context_window=2000,
        remaining_context_tokens=0,
        primary=RateLimitWindow(
            name="primary",
            used_percent=50.0,
            remaining_percent=50.0,
            window_minutes=300,
            resets_at_timestamp=1780632000,
        ),
        secondary=RateLimitWindow(
            name="secondary",
            used_percent=40.0,
            remaining_percent=60.0,
            window_minutes=10080,
            resets_at_timestamp=1780848000,
        ),
        plan_type="pro",
    )

    assert should_alert(snapshot, threshold_percent=20.0, weekly_threshold_percent=10.0) is False


def test_due_reset_notifications_when_reset_passed_emits_once() -> None:
    state = NotificationState()

    first = due_reset_notifications(_snapshot(), now_timestamp=1780632001, state=state)
    second = due_reset_notifications(_snapshot(), now_timestamp=1780632002, state=state)

    assert first == ["✅ 5시간 코덱스 한도가 초기화되었습니다."]
    assert second == []


def test_due_window_reset_notifications_when_window_changes_emits_once() -> None:
    state = NotificationState()
    baseline = due_window_reset_notifications(
        _snapshot(),
        primary_threshold_percent=20.0,
        weekly_threshold_percent=10.0,
        state=state,
    )
    snapshot = UsageSnapshot(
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

    first = due_window_reset_notifications(
        snapshot,
        primary_threshold_percent=20.0,
        weekly_threshold_percent=10.0,
        state=state,
    )
    second = due_window_reset_notifications(
        snapshot,
        primary_threshold_percent=20.0,
        weekly_threshold_percent=10.0,
        state=state,
    )

    assert baseline == []
    assert len(first) == 1
    assert "✅ 코덱스 5시간 한도 초기화" in first[0]
    assert "🔄 다음 5시간 초기화: 06/05 18:00" in first[0]
    assert "이번 세션 토큰" not in first[0]
    assert "<b>⏱ 5시간 한도:" not in first[0]
    assert second == []
    assert state.reset_notified == {"primary:1780632000"}
    assert state.observed_reset_windows == {"primary:1780650000", "secondary:1780848000"}


def test_due_usage_notifications_when_known_reset_deadline_passes_emits_once() -> None:
    state = NotificationState(
        observed_reset_windows={"primary:1780632000", "secondary:1780848000"},
    )

    notifications = due_usage_notifications(
        _snapshot(),
        primary_threshold_percent=1.0,
        weekly_threshold_percent=1.0,
        state=state,
        now_timestamp=1780632000,
    )
    message = build_usage_alert_message(
        _snapshot(),
        notifications,
        primary_threshold_percent=1.0,
        weekly_threshold_percent=1.0,
    )

    assert len(notifications.reset_notifications) == 1
    assert state.reset_notified == set()
    assert state.observed_reset_windows == {"primary:1780632000", "secondary:1780848000"}
    assert message is not None
    assert "✅ 코덱스 5시간 한도 초기화" in message
    assert "🔄 5시간 초기화: 06/05 13:00" in message


def test_due_usage_notifications_suppresses_rollover_after_due_alert() -> None:
    state = NotificationState(
        reset_notified={"primary:1780632000"},
        observed_reset_windows={"primary:1780632000", "secondary:1780848000"},
    )
    snapshot = UsageSnapshot(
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

    notifications = due_usage_notifications(
        snapshot,
        primary_threshold_percent=1.0,
        weekly_threshold_percent=1.0,
        state=state,
        now_timestamp=1780632001,
    )
    message = build_usage_alert_message(
        snapshot,
        notifications,
        primary_threshold_percent=1.0,
        weekly_threshold_percent=1.0,
    )

    assert len(notifications.reset_notifications) == 1
    assert notifications.reset_notifications[0].message is None
    assert message is None


def test_due_window_reset_notifications_ignores_older_window_after_newer_window_was_seen() -> None:
    state = NotificationState()
    old_snapshot = _snapshot()
    new_snapshot = UsageSnapshot(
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

    baseline = due_window_reset_notifications(
        old_snapshot,
        primary_threshold_percent=20.0,
        weekly_threshold_percent=10.0,
        state=state,
    )
    first_new_window = due_window_reset_notifications(
        new_snapshot,
        primary_threshold_percent=20.0,
        weekly_threshold_percent=10.0,
        state=state,
    )
    stale_old_window = due_window_reset_notifications(
        old_snapshot,
        primary_threshold_percent=20.0,
        weekly_threshold_percent=10.0,
        state=state,
    )
    repeated_new_window = due_window_reset_notifications(
        new_snapshot,
        primary_threshold_percent=20.0,
        weekly_threshold_percent=10.0,
        state=state,
    )

    assert baseline == []
    assert len(first_new_window) == 1
    assert stale_old_window == []
    assert repeated_new_window == []
    assert state.reset_notified == {"primary:1780632000"}
    assert state.observed_reset_windows == {"primary:1780650000", "secondary:1780848000"}


def test_due_threshold_notifications_when_five_hour_limit_below_threshold_emits_once() -> None:
    state = NotificationState()

    first = due_threshold_notifications(
        _snapshot(),
        primary_threshold_percent=20.0,
        weekly_threshold_percent=10.0,
        state=state,
    )
    second = due_threshold_notifications(
        _snapshot(),
        primary_threshold_percent=20.0,
        weekly_threshold_percent=10.0,
        state=state,
    )

    assert len(first) == 1
    assert "🚨 코덱스 5시간 한도 알림" in first[0]
    assert "⚠️ 5시간 한도 잔여: 12.0% (20.0% 미만)" in first[0]
    assert "<b>⏱ 5시간 한도: 12.0% 남음 (88.0% 사용)</b>" in first[0]
    assert second == []


def test_due_threshold_notifications_when_weekly_limit_below_threshold_emits_once() -> None:
    state = NotificationState()
    snapshot = UsageSnapshot(
        source="fixture.jsonl",
        observed_at="2026-06-05T00:30:00.000Z",
        total_tokens=500,
        last_total_tokens=30,
        model_context_window=2000,
        remaining_context_tokens=1500,
        primary=RateLimitWindow(
            name="primary",
            used_percent=70.0,
            remaining_percent=30.0,
            window_minutes=300,
            resets_at_timestamp=1780632000,
        ),
        secondary=RateLimitWindow(
            name="secondary",
            used_percent=92.0,
            remaining_percent=8.0,
            window_minutes=10080,
            resets_at_timestamp=1780848000,
        ),
        plan_type="pro",
    )

    first = due_threshold_notifications(
        snapshot,
        primary_threshold_percent=20.0,
        weekly_threshold_percent=10.0,
        state=state,
    )
    second = due_threshold_notifications(
        snapshot,
        primary_threshold_percent=20.0,
        weekly_threshold_percent=10.0,
        state=state,
    )

    assert len(first) == 1
    assert "🚨 코덱스 주간 한도 알림" in first[0]
    assert "⚠️ 주간 한도 잔여: 8.0% (10.0% 미만)" in first[0]
    assert "<b>📅 주간 한도: 8.0% 남음 (92.0% 사용)</b>" in first[0]
    assert second == []


def test_due_usage_notifications_collects_combined_conditions_without_mutating_state() -> None:
    state = NotificationState(
        observed_reset_windows={"primary:1780632000", "secondary:1780848000"},
    )
    snapshot = UsageSnapshot(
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

    notifications = due_usage_notifications(
        snapshot,
        primary_threshold_percent=20.0,
        weekly_threshold_percent=10.0,
        state=state,
    )
    message = build_usage_alert_message(
        snapshot,
        notifications,
        primary_threshold_percent=20.0,
        weekly_threshold_percent=10.0,
    )

    assert len(notifications.reset_notifications) == 2
    assert len(notifications.threshold_notifications) == 2
    assert state.reset_notified == set()
    assert state.observed_reset_windows == {"primary:1780632000", "secondary:1780848000"}
    assert state.threshold_notified == set()
    assert message is not None
    assert message.count("📊 코덱스 사용량 알림") == 1
    assert "✅ 코덱스 5시간 한도 초기화" in message
    assert "🚨 코덱스 주간 한도 알림" in message


def test_telegram_client_sends_message_and_reads_chat_ids() -> None:
    CaptureHandler.requests = []
    server = ThreadingHTTPServer(("127.0.0.1", 0), CaptureHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base_url = f"http://127.0.0.1:{server.server_port}"

    try:
        client = TelegramClient(token="test-token", base_url=base_url, timeout_seconds=2.0)
        assert client.get_chat_ids() == [555]
        client.send_message(chat_id="123", text="hello")
    finally:
        server.shutdown()
        thread.join(timeout=5)
        server.server_close()

    assert CaptureHandler.requests[0][0] == "/bottest-token/getUpdates"
    assert CaptureHandler.requests[1][0] == "/bottest-token/sendMessage"
    assert CaptureHandler.requests[1][1] == {"chat_id": "123", "text": "hello"}
