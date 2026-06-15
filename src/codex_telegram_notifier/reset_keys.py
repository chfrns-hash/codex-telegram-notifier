from __future__ import annotations


def reset_key_prefix(key: str) -> str | None:
    for key_prefix in ("primary", "secondary"):
        if key.startswith(f"{key_prefix}:"):
            return key_prefix
    return None


def timestamp_from_reset_key(key: str, *, key_prefix: str) -> int | None:
    prefix = f"{key_prefix}:"
    if not key.startswith(prefix):
        return None
    suffix = key.removeprefix(prefix)
    if not suffix.isdecimal():
        return None
    return int(suffix)


def window_label(key_prefix: str) -> str:
    return "주간" if key_prefix == "secondary" else "5시간"


def latest_reset_timestamp(keys: set[str], *, key_prefix: str) -> int | None:
    latest: int | None = None
    prefix = f"{key_prefix}:"
    for key in keys:
        suffix = key.removeprefix(prefix)
        if not suffix.isdecimal():
            continue
        timestamp = int(suffix)
        if latest is None or timestamp > latest:
            latest = timestamp
    return latest
