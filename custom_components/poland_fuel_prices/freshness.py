"""Bounded cached data and server-requested retry delays."""
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

CACHE_MAX_AGE = timedelta(hours=27)  # A 25-hour DST day plus the two-hour alert grace.
POLL_INTERVAL = timedelta(days=1)


def updated_snapshot(parsed, previous, fetched_at):
    """Distinguish a successful check from an observed source data change."""
    metadata = {'last_success', 'last_data_change'}
    previous_payload = {key: value for key, value in previous.items() if key not in metadata}
    changed_at = previous.get('last_data_change') if parsed == previous_payload else None
    return {**parsed, 'last_success': fetched_at,
            'last_data_change': changed_at or fetched_at}


def snapshot_age(data, now):
    try:
        fetched = datetime.fromisoformat(data['last_success'])
        if fetched.tzinfo is None:
            return None
        age = now - fetched
        return age if age >= timedelta(0) else None
    except (KeyError, TypeError, ValueError):
        return None


def usable_snapshot(data, now):
    age = snapshot_age(data, now)
    return age is not None and age <= CACHE_MAX_AGE


def fetch_status(data, now):
    if data.get('awaiting_schedule'):
        return 'waiting'
    if data.get('ok') and usable_snapshot(data, now):
        return 'ok'
    return 'stale' if usable_snapshot(data, now) else 'error'


def retry_after_seconds(value, now):
    """Support both HTTP Retry-After formats without retrying before requested."""
    if not value:
        return None
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        try:
            when = parsedate_to_datetime(value)
            if when.tzinfo is None:
                when = when.replace(tzinfo=timezone.utc)
            return max(0, (when - now).total_seconds())
        except (TypeError, ValueError, OverflowError):
            return None
