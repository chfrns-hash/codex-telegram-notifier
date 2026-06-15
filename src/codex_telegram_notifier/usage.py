from __future__ import annotations

import glob
import json
import shlex
import subprocess
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from codex_telegram_notifier.models import RateLimitWindow, UsageSnapshot


@dataclass(frozen=True, slots=True)
class UsageError(Exception):
    message: str

    def __str__(self) -> str:
        return self.message


@dataclass(frozen=True, slots=True)
class JsonUsageSource:
    path: Path

    def read(self) -> UsageSnapshot:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError as exc:
            raise UsageError(message=f"Usage JSON not found: {self.path}") from exc
        except json.JSONDecodeError as exc:
            raise UsageError(message=f"Usage JSON is invalid: {self.path}") from exc
        if not isinstance(raw, dict):
            raise UsageError(message="Usage JSON must be an object")
        return snapshot_from_mapping(raw, source=str(self.path))


@dataclass(frozen=True, slots=True)
class CommandUsageSource:
    command: str

    def read(self) -> UsageSnapshot:
        try:
            completed = subprocess.run(
                shlex.split(self.command),
                check=True,
                capture_output=True,
                text=True,
                timeout=15,
            )
        except subprocess.CalledProcessError as exc:
            raise UsageError(message=f"Usage command failed: {self.command}") from exc
        except subprocess.TimeoutExpired as exc:
            raise UsageError(message=f"Usage command timed out: {self.command}") from exc
        raw = json.loads(completed.stdout)
        if not isinstance(raw, dict):
            raise UsageError(message="Usage command must print a JSON object")
        return snapshot_from_mapping(raw, source=self.command)


@dataclass(frozen=True, slots=True)
class SessionUsage:
    latest: UsageSnapshot
    latest_limits: UsageSnapshot | None


def session_paths(pattern: str) -> list[Path]:
    expanded = str(Path(pattern).expanduser())
    return [Path(path) for path in glob.glob(expanded, recursive=True)]


def snapshot_from_mapping(
    data: Mapping[str, object],
    *,
    source: str,
) -> UsageSnapshot:
    remaining = _int_alias(data, ("remaining_tokens", "remaining", "context_remaining"))
    limit = _int_alias(data, ("token_limit", "total_tokens", "context_window_size"))
    used = _int_alias(data, ("used_tokens", "used", "tokens_used"))
    if used == 0 and limit > 0 and remaining >= 0:
        used = max(limit - remaining, 0)
    if remaining == 0 and limit > 0 and used > 0:
        remaining = max(limit - used, 0)
    reset_at = _str_alias(data, ("reset_at", "resets_at", "next_reset_at")) or ""
    return UsageSnapshot(
        used_tokens=used,
        remaining_tokens=remaining,
        token_limit=limit,
        initialized_at=_str_alias(data, ("initialized_at", "init_at", "window_started_at")) or "",
        reset_at=reset_at,
        source=source,
    )


def read_latest_usage(paths: Iterable[Path]) -> UsageSnapshot | None:
    newest: tuple[str, float, SessionUsage] | None = None
    for path in paths:
        session = _read_session_file(path)
        if session is None:
            continue
        candidate = session.latest
        modified_at = path.stat().st_mtime
        key = (candidate.observed_at, modified_at)
        if newest is None or key > (newest[0], newest[1]):
            newest = (key[0], key[1], session)
    if newest is None:
        return None
    selected_session = newest[2]
    if _has_rate_limits(selected_session.latest) or selected_session.latest_limits is None:
        return selected_session.latest
    return _with_rate_limits(selected_session.latest, selected_session.latest_limits)


def _read_session_file(path: Path) -> SessionUsage | None:
    snapshot: UsageSnapshot | None = None
    latest_limits: UsageSnapshot | None = None
    try:
        handle = path.open("r", encoding="utf-8")
    except FileNotFoundError:
        return None
    with handle:
        for line in handle:
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(event, dict):
                continue
            parsed = _parse_token_event(event, source=str(path))
            if parsed is not None:
                snapshot = parsed
                if _has_rate_limits(parsed):
                    latest_limits = parsed
    if snapshot is None:
        return None
    return SessionUsage(latest=snapshot, latest_limits=latest_limits)


def _parse_token_event(event: Mapping[str, object], *, source: str) -> UsageSnapshot | None:
    if event.get("type") != "event_msg":
        return None
    payload = event.get("payload")
    if not isinstance(payload, dict) or payload.get("type") != "token_count":
        return None
    info = payload.get("info")
    if not isinstance(info, dict):
        return None
    total_usage = _mapping(info.get("total_token_usage"))
    total_tokens = _int_value(total_usage, "total_tokens", 0)
    window = _int_value(info, "model_context_window", total_tokens)
    remaining = max(window - total_tokens, 0)
    last_usage = _mapping(info.get("last_token_usage"))
    rate_limits = _mapping(payload.get("rate_limits"))
    reached_type = rate_limits.get("rate_limit_reached_type")
    reached_window = reached_type if isinstance(reached_type, str) else ""
    observed_at = str(event.get("timestamp", ""))
    observed_timestamp = _parse_timestamp(observed_at)
    primary = _drop_expired_window(
        _parse_window(
            "primary",
            _mapping(rate_limits.get("primary")),
            reached_window=reached_window,
        ),
        observed_timestamp=observed_timestamp,
    )
    if primary is None:
        primary = _empty_window("primary")
    secondary_data = rate_limits.get("secondary")
    secondary_window = (
        _parse_window("secondary", secondary_data, reached_window=reached_window)
        if isinstance(secondary_data, dict)
        else None
    )
    secondary = _drop_expired_window(
        secondary_window,
        observed_timestamp=observed_timestamp,
    )
    reset_at = (
        _timestamp_to_iso(primary.resets_at_timestamp) if primary.resets_at_timestamp > 0 else ""
    )
    plan_type = rate_limits.get("plan_type")
    return UsageSnapshot(
        source=source,
        observed_at=observed_at,
        total_tokens=total_tokens,
        last_total_tokens=_int_value(last_usage, "total_tokens", 0),
        model_context_window=window,
        remaining_context_tokens=remaining,
        primary=primary,
        secondary=secondary,
        initialized_at=observed_at,
        reset_at=reset_at,
        plan_type=plan_type if isinstance(plan_type, str) else None,
    )


def _drop_expired_window(
    window: RateLimitWindow | None,
    *,
    observed_timestamp: int | None,
) -> RateLimitWindow | None:
    if window is None:
        return None
    if (
        observed_timestamp is not None
        and window.resets_at_timestamp > 0
        and window.resets_at_timestamp <= observed_timestamp
    ):
        return None
    return window


def _empty_window(name: str) -> RateLimitWindow:
    return RateLimitWindow(
        name=name,
        used_percent=0.0,
        remaining_percent=100.0,
        window_minutes=0,
        resets_at_timestamp=0,
    )


def _parse_timestamp(value: str) -> int | None:
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return int(parsed.timestamp())


def _parse_window(
    name: str,
    data: Mapping[str, object],
    *,
    reached_window: str,
) -> RateLimitWindow:
    used_percent = (
        100.0
        if _is_reached_window(name, reached_window)
        else _float_value(
            data,
            "used_percent",
            0.0,
        )
    )
    return RateLimitWindow(
        name=name,
        used_percent=used_percent,
        remaining_percent=max(100.0 - used_percent, 0.0),
        window_minutes=_int_value(data, "window_minutes", 0),
        resets_at_timestamp=_int_value(data, "resets_at", 0),
    )


def _is_reached_window(name: str, reached_window: str) -> bool:
    return reached_window == name or reached_window in {"all", "both"}


def _has_rate_limits(snapshot: UsageSnapshot) -> bool:
    if _is_limit_placeholder(snapshot):
        return False
    return (
        snapshot.primary.window_minutes > 0
        or snapshot.primary.resets_at_timestamp > 0
        or snapshot.primary.used_percent > 0
        or snapshot.secondary is not None
    )


def _is_limit_placeholder(snapshot: UsageSnapshot) -> bool:
    return (
        snapshot.primary.used_percent == 0.0
        and snapshot.primary.window_minutes > 0
        and snapshot.primary.resets_at_timestamp > 0
        and snapshot.remaining_context_tokens == 0
        and snapshot.total_tokens >= snapshot.model_context_window
    )


def _with_rate_limits(snapshot: UsageSnapshot, limits: UsageSnapshot) -> UsageSnapshot:
    observed_timestamp = _parse_timestamp(snapshot.observed_at)
    primary = _drop_expired_window(
        limits.primary,
        observed_timestamp=observed_timestamp,
    )
    if primary is None:
        primary = _empty_window("primary")
    secondary = _drop_expired_window(
        limits.secondary,
        observed_timestamp=observed_timestamp,
    )
    reset_at = (
        _timestamp_to_iso(primary.resets_at_timestamp) if primary.resets_at_timestamp > 0 else ""
    )
    return UsageSnapshot(
        source=snapshot.source,
        observed_at=snapshot.observed_at,
        total_tokens=snapshot.total_tokens,
        last_total_tokens=snapshot.last_total_tokens,
        model_context_window=snapshot.model_context_window,
        remaining_context_tokens=snapshot.remaining_context_tokens,
        primary=primary,
        secondary=secondary,
        initialized_at=snapshot.initialized_at,
        reset_at=reset_at,
        plan_type=snapshot.plan_type or limits.plan_type,
    )


def _mapping(value: object) -> Mapping[str, object]:
    if isinstance(value, dict):
        return value
    return {}


def _int_alias(data: Mapping[str, object], aliases: tuple[str, ...]) -> int:
    for alias in aliases:
        value = data.get(alias)
        if isinstance(value, int):
            return value
        if isinstance(value, float):
            return int(value)
        if isinstance(value, str) and value.isdecimal():
            return int(value)
    return 0


def _str_alias(data: Mapping[str, object], aliases: tuple[str, ...]) -> str | None:
    for alias in aliases:
        value = data.get(alias)
        if isinstance(value, str) and value != "":
            return value
    return None


def _int_value(data: Mapping[str, object], key: str, default: int) -> int:
    value = data.get(key)
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    return default


def _float_value(data: Mapping[str, object], key: str, default: float) -> float:
    value = data.get(key)
    if isinstance(value, int | float):
        return float(value)
    return default


def _timestamp_to_iso(timestamp: int) -> str:
    return datetime.fromtimestamp(timestamp).astimezone().isoformat(timespec="seconds")
