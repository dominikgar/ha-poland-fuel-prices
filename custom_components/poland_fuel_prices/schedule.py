"""One daily fetch in Polish local time, independent of restarts and DST."""
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

POLAND = ZoneInfo('Europe/Warsaw')
FETCH_HOUR = 18
FETCH_SCHEDULE = '18:00 Europe/Warsaw'


def next_daily_fetch(now, not_before=None):
    day = now.astimezone(POLAND).date()
    if not_before is not None:
        day = max(day, not_before.astimezone(POLAND).date())
    candidate = datetime.combine(day, time(FETCH_HOUR), tzinfo=POLAND)
    if candidate <= now or (not_before is not None and candidate < not_before):
        candidate = datetime.combine(day + timedelta(days=1), time(FETCH_HOUR), tzinfo=POLAND)
    return candidate.astimezone(timezone.utc)
