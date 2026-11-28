from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

CN_TZ = ZoneInfo("Asia/Shanghai")
UTC = timezone.utc


def now_utc() -> datetime:
    return datetime.now(UTC)


def now_cn() -> datetime:
    return datetime.now(CN_TZ)


def iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC).isoformat(timespec="seconds")


def parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt


def human_remaining(deadline: datetime | None, now: datetime | None = None) -> str:
    if deadline is None:
        return "截止时间未知"
    now = now or now_utc()
    seconds = int((deadline - now).total_seconds())
    if seconds <= 0:
        return "已截止"
    days, rem = divmod(seconds, 86400)
    hours, rem = divmod(rem, 3600)
    minutes = rem // 60
    if days:
        return f"{days} 天 {hours} 小时"
    if hours:
        return f"{hours} 小时 {minutes} 分"
    return f"{max(1, minutes)} 分钟"


def in_quiet_hours(now: datetime, start: str, end: str) -> bool:
    """Cross-midnight safe quiet-hours check. Invalid/empty values mean disabled."""
    try:
        sh, sm = [int(x) for x in start.split(":")]
        eh, em = [int(x) for x in end.split(":")]
    except (ValueError, AttributeError):
        return False
    if not (0 <= sh <= 23 and 0 <= eh <= 23 and 0 <= sm <= 59 and 0 <= em <= 59):
        return False
    cur = now.hour * 60 + now.minute
    s, e = sh * 60 + sm, eh * 60 + em
    if s == e:
        return False
    return s <= cur < e if s < e else (cur >= s or cur < e)


def next_quiet_end(now: datetime, end: str) -> datetime:
    try:
        eh, em = [int(x) for x in end.split(":")]
    except (ValueError, AttributeError):
        return now
    candidate = now.replace(hour=eh, minute=em, second=0, microsecond=0)
    if candidate <= now:
        candidate += timedelta(days=1)
    return candidate
