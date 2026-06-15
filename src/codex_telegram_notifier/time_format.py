from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Final

KST: Final = timezone(timedelta(hours=9))


def format_timestamp(timestamp: int) -> str:
    return datetime.fromtimestamp(timestamp, tz=KST).strftime("%m/%d %H:%M")
