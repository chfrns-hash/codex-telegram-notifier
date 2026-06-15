from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class RateLimitWindow:
    name: str
    used_percent: float
    remaining_percent: float
    window_minutes: int
    resets_at_timestamp: int


@dataclass(frozen=True, slots=True, init=False)
class UsageSnapshot:
    used_tokens: int
    remaining_tokens: int
    token_limit: int
    initialized_at: str
    reset_at: str
    source: str
    observed_at: str
    total_tokens: int
    last_total_tokens: int
    model_context_window: int
    remaining_context_tokens: int
    primary: RateLimitWindow
    secondary: RateLimitWindow | None
    plan_type: str | None

    def __init__(
        self,
        *,
        used_tokens: int | None = None,
        remaining_tokens: int | None = None,
        token_limit: int | None = None,
        initialized_at: str | None = None,
        reset_at: str | None = None,
        source: str,
        observed_at: str | None = None,
        total_tokens: int | None = None,
        last_total_tokens: int = 0,
        model_context_window: int | None = None,
        remaining_context_tokens: int | None = None,
        primary: RateLimitWindow | None = None,
        secondary: RateLimitWindow | None = None,
        plan_type: str | None = None,
    ) -> None:
        effective_total = total_tokens if total_tokens is not None else used_tokens
        effective_limit = model_context_window if model_context_window is not None else token_limit
        if effective_total is None:
            raise TypeError("used_tokens or total_tokens is required")
        if effective_limit is None:
            raise TypeError("token_limit or model_context_window is required")
        effective_remaining = (
            remaining_context_tokens if remaining_context_tokens is not None else remaining_tokens
        )
        if effective_remaining is None:
            effective_remaining = max(effective_limit - effective_total, 0)
        effective_primary = primary or RateLimitWindow(
            name="primary",
            used_percent=0.0,
            remaining_percent=100.0,
            window_minutes=0,
            resets_at_timestamp=0,
        )
        object.__setattr__(self, "used_tokens", effective_total)
        object.__setattr__(self, "remaining_tokens", effective_remaining)
        object.__setattr__(self, "token_limit", effective_limit)
        object.__setattr__(self, "initialized_at", initialized_at or observed_at or "")
        object.__setattr__(self, "reset_at", reset_at or "")
        object.__setattr__(self, "source", source)
        object.__setattr__(self, "observed_at", observed_at or initialized_at or "")
        object.__setattr__(self, "total_tokens", effective_total)
        object.__setattr__(self, "last_total_tokens", last_total_tokens)
        object.__setattr__(self, "model_context_window", effective_limit)
        object.__setattr__(self, "remaining_context_tokens", effective_remaining)
        object.__setattr__(self, "primary", effective_primary)
        object.__setattr__(self, "secondary", secondary)
        object.__setattr__(self, "plan_type", plan_type)

    def format_report(self) -> str:
        lines = [
            "📊 코덱스 사용량 알림",
            f"🧮 사용 토큰: {self.used_tokens:,} / {self.token_limit:,}",
            f"🧠 잔여 토큰: {self.remaining_tokens:,}",
            f"📁 출처: {self.source}",
        ]
        if self.initialized_at:
            lines.append(f"🕘 시작 시간: {self.initialized_at}")
        if self.reset_at:
            lines.append(f"🔄 초기화 시간: {self.reset_at}")
        if self.primary.window_minutes > 0:
            lines.append(f"⏱ 5시간 잔여율: {self.primary.remaining_percent:.1f}%")
        return "\n".join(lines)


__all__ = ["RateLimitWindow", "UsageSnapshot"]
