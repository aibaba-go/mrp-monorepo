from datetime import UTC, datetime, time
from zoneinfo import ZoneInfo

import pytest

from app.core.jobs.registry import DailySchedule, JobRegistry

SCHEDULE = DailySchedule("nightly", time(2, 0), ZoneInfo("Asia/Bangkok"))


@pytest.mark.parametrize(
    ("now", "planned"),
    [
        # 02:00 in Bangkok is 19:00 UTC on the day before
        ("2027-01-10T18:59:59+00:00", "2027-01-09T19:00:00+00:00"),
        ("2027-01-10T19:00:00+00:00", "2027-01-10T19:00:00+00:00"),
        ("2027-01-11T10:00:00+00:00", "2027-01-10T19:00:00+00:00"),
    ],
)
def test_latest_due(now, planned):
    due = SCHEDULE.latest_due(datetime.fromisoformat(now))
    assert due.astimezone(UTC).isoformat() == planned


async def _nothing(context) -> None: ...


def test_registry_refuses_mistakes():
    registry = JobRegistry()
    registry.register("a", _nothing)
    with pytest.raises(ValueError, match="twice"):
        registry.register("a", _nothing)
    with pytest.raises(ValueError, match="unknown"):
        registry.schedule_daily("b", time(2, 0), ZoneInfo("Asia/Bangkok"))
