"""Current time in one place, so tests can move it."""

from datetime import UTC, date, datetime, time
from zoneinfo import ZoneInfo

from app.core.errors import wrong

ZONE = ZoneInfo("Asia/Bangkok")  # until a company can choose its own


def utcnow() -> datetime:
    return datetime.now(UTC)


def local_today() -> date:
    return utcnow().astimezone(ZONE).date()


def moment_of(day: date | None, field: str) -> datetime:
    """When something was done on a day that somebody has typed into `field`: today or without a
    day now, an earlier day from its beginning."""
    today = local_today()
    if day is None or day == today:
        return utcnow()
    if day > today:
        raise wrong(field, "in_future")
    if day.year < 1900:  # a slip, like 0026
        raise wrong(field)
    return datetime.combine(day, time(), ZONE).astimezone(UTC)
