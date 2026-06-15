from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Protocol

from codex_telegram_notifier.models import UsageSnapshot
from codex_telegram_notifier.notify import (
    NotificationState,
    UsageAlertNotifications,
    build_report,
    build_reset_alert_message,
    build_usage_alert_message,
    due_observed_reset_notifications,
    due_usage_notifications,
    mark_threshold_notified,
    mark_window_reset_notified,
)
from codex_telegram_notifier.state import NotifierState, StateStore
from codex_telegram_notifier.usage_freshness import is_usage_snapshot_fresh


@dataclass(frozen=True, slots=True)
class TelegramUpdate:
    update_id: int
    chat_id: str
    text: str


class BotGateway(Protocol):
    def get_updates(self, *, offset: int | None, timeout_seconds: int) -> list[TelegramUpdate]:
        raise NotImplementedError

    def send_message(self, text: str | None = None, *, chat_id: str | None = None) -> None:
        raise NotImplementedError


@dataclass(slots=True)
class BotRunner:
    gateway: BotGateway
    allowed_chat_id: str | None
    usage_reader: Callable[[], UsageSnapshot | None]
    threshold_percent: float
    weekly_threshold_percent: float = 10.0
    alerts_enabled: bool = False
    alert_chat_id: str | None = None
    notification_state: NotificationState = field(default_factory=NotificationState)
    state_store: StateStore | None = None
    now: Callable[[], float] = time.time

    def __post_init__(self) -> None:
        if self.alert_chat_id is None:
            self.alert_chat_id = self.allowed_chat_id
        if self.allowed_chat_id is None:
            self.allowed_chat_id = self.alert_chat_id

    def poll_forever(
        self,
        *,
        poll_timeout_seconds: int = 30,
        idle_sleep_seconds: float = 1.0,
    ) -> None:
        offset: int | None = None
        while True:
            try:
                offset = self.poll_once(offset=offset, poll_timeout_seconds=poll_timeout_seconds)
            except RuntimeError:
                time.sleep(idle_sleep_seconds)
                continue
            time.sleep(idle_sleep_seconds)

    def poll_once(
        self,
        *,
        offset: int | None,
        poll_timeout_seconds: int = 0,
    ) -> int | None:
        next_offset = offset
        snapshot = self.usage_reader()
        handled_usage_alerts = self._send_due_usage_alerts(snapshot=snapshot)
        updates = self.gateway.get_updates(
            offset=offset,
            timeout_seconds=poll_timeout_seconds,
        )
        for update in updates:
            next_offset = update.update_id + 1
            self._handle_update(update, snapshot=snapshot)
        if not handled_usage_alerts:
            self._send_due_usage_alerts(snapshot=snapshot)
        return next_offset

    def _handle_update(self, update: TelegramUpdate, snapshot: UsageSnapshot | None = None) -> None:
        if self.allowed_chat_id is None or update.chat_id != self.allowed_chat_id:
            return
        if self.alert_chat_id != update.chat_id:
            self.alert_chat_id = update.chat_id
            self._persist_bot_state()
        command = update.text.strip().split(maxsplit=1)[0].lower()
        match command:
            case "/start" | "/help":
                self.gateway.send_message(
                    chat_id=update.chat_id,
                    text=(
                        "✅ 코덱스 알림 서비스가 실행 중입니다.\n"
                        "📊 /usage - 현재 코덱스 잔여량\n"
                        "✅ /status - 서비스 상태\n"
                        "❔ /help - 명령어"
                    ),
                )
            case "/status":
                self.gateway.send_message(
                    chat_id=update.chat_id,
                    text="✅ 코덱스 알림 서비스가 실행 중입니다.",
                )
            case "/usage" | "/once":
                self.gateway.send_message(chat_id=update.chat_id, text=self._usage_text(snapshot))
            case _:
                self.gateway.send_message(
                    chat_id=update.chat_id,
                    text="알 수 없는 명령입니다. /usage 또는 /help 를 보내주세요.",
                )

    def _usage_text(self, snapshot: UsageSnapshot | None = None) -> str:
        if snapshot is None:
            snapshot = self.usage_reader()
        if snapshot is None:
            return "⚠️ 아직 코덱스 사용량 데이터를 찾지 못했습니다."
        report = build_report(
            snapshot,
            threshold_percent=self.threshold_percent,
            weekly_threshold_percent=self.weekly_threshold_percent,
        )
        lines = [report]
        if is_usage_snapshot_fresh(snapshot, now_timestamp=int(self.now())):
            return "\n".join(lines)
        lines.append("⚠️ 사용량 데이터가 15분보다 오래되어 최신 상태가 아닐 수 있습니다.")
        return "\n".join(lines)

    def _send_due_usage_alerts(self, snapshot: UsageSnapshot | None = None) -> bool:
        if not self.alerts_enabled:
            return False
        now_timestamp = int(self.now())
        if snapshot is None:
            snapshot = self.usage_reader()
        if snapshot is None:
            return self._send_due_observed_reset_alerts(now_timestamp=now_timestamp)
        include_thresholds = is_usage_snapshot_fresh(snapshot, now_timestamp=now_timestamp)
        notifications = due_usage_notifications(
            snapshot,
            primary_threshold_percent=self.threshold_percent,
            weekly_threshold_percent=self.weekly_threshold_percent,
            state=self.notification_state,
            now_timestamp=now_timestamp,
            include_thresholds=include_thresholds,
        )
        if not notifications.has_due_state():
            return False
        message = build_usage_alert_message(
            snapshot,
            notifications,
            primary_threshold_percent=self.threshold_percent,
            weekly_threshold_percent=self.weekly_threshold_percent,
        )
        if self.alert_chat_id is None:
            self._persist_observed_reset_windows(notifications)
            return False
        if message is not None:
            self.gateway.send_message(chat_id=self.alert_chat_id, text=message)
        for notification in notifications.reset_notifications:
            mark_window_reset_notified(self.notification_state, notification)
        for notification in notifications.threshold_notifications:
            mark_threshold_notified(self.notification_state, notification)
        self._persist_bot_state()
        return True

    def _persist_observed_reset_windows(self, notifications: UsageAlertNotifications) -> None:
        before = self._notification_state_key()
        for notification in notifications.reset_notifications:
            if notification.message is None:
                mark_window_reset_notified(self.notification_state, notification)
        if self._notification_state_key() != before:
            self._persist_bot_state()

    def _send_due_observed_reset_alerts(self, *, now_timestamp: int) -> bool:
        if self.alert_chat_id is None:
            return False
        notifications = due_observed_reset_notifications(
            state=self.notification_state,
            now_timestamp=now_timestamp,
        )
        if not notifications.has_due_state():
            return False
        message = build_reset_alert_message(notifications)
        if message is not None:
            self.gateway.send_message(chat_id=self.alert_chat_id, text=message)
        for notification in notifications.reset_notifications:
            mark_window_reset_notified(self.notification_state, notification)
        self._persist_bot_state()
        return True

    def _notification_state_key(self) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
        return (
            tuple(sorted(self.notification_state.reset_notified)),
            tuple(sorted(self.notification_state.threshold_notified)),
            tuple(sorted(self.notification_state.observed_reset_windows)),
        )

    def _persist_bot_state(self) -> None:
        if self.state_store is None:
            return
        current = self.state_store.read()
        self.state_store.write(
            NotifierState(
                last_reset_at=current.last_reset_at,
                alert_chat_id=self.alert_chat_id,
                reset_notified=tuple(sorted(self.notification_state.reset_notified)),
                threshold_notified=tuple(sorted(self.notification_state.threshold_notified)),
                observed_reset_windows=tuple(
                    sorted(self.notification_state.observed_reset_windows)
                ),
            )
        )
