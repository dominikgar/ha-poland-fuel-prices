"""Current-only official downloads and distinct check/change timestamps."""
import asyncio
from datetime import date, datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

import aiohttp
import pytest
from test_parser import p
from test_source_changes import LISTING, DETAIL, URL
from test_freshness import load_coordinator, Hass, Store

NOW = datetime(2026, 12, 29, 10, 0, tzinfo=timezone.utc)
CURRENT = LISTING.replace(URL, URL + '-current').replace('11 grudnia', '29 grudnia').replace('10.12.2026', '28.12.2026').replace('6,99.', '6,99 zł/l.')
ARCHIVE = LISTING.replace(URL, URL + '-archive')


def make_coordinator(source='government'):
    obj = object.__new__(load_coordinator())
    obj.hass = Hass()
    obj.source = source
    obj.url = p.GOV_URL if source == 'government' else p.MARKET_URL
    obj.snapshot = {}
    obj.store = Store()
    obj.parser = obj._async_fetch.__func__.__globals__['parse_government'] if source == 'government' else lambda _: {}
    return obj


def test_expired_incomplete_announcements_do_not_block_current_prices():
    data = p.parse_government(ARCHIVE + CURRENT, today=date(2026, 12, 29))
    assert len(data['records']) == 1
    assert data['records'][0]['valid_from'] == '2026-12-29'


def test_coordinator_never_downloads_expired_article():
    obj = make_coordinator()
    obj._async_fetch_text = AsyncMock(return_value=ARCHIVE + CURRENT)
    clock = obj._async_update_data.__func__.__globals__['dt_util']
    with patch.object(clock, 'utcnow', return_value=NOW):
        data = asyncio.run(obj._async_update_data())
    assert data['ok']
    obj._async_fetch_text.assert_awaited_once_with(p.GOV_URL)


def test_incomplete_announcement_is_not_skipped_on_last_valid_day():
    with pytest.raises(p.GovernmentDetailsRequired) as exc:
        p.parse_government(LISTING, today=date(2026, 12, 11))
    assert exc.value.urls == [URL]


def test_future_incomplete_announcement_still_requires_verified_prices():
    with pytest.raises(p.GovernmentDetailsRequired):
        p.parse_government(LISTING, today=date(2026, 12, 10))


def test_only_expired_announcements_cannot_claim_current_success():
    with pytest.raises(ValueError) as exc:
        p.parse_government(LISTING, today=date(2026, 12, 12))
    assert not isinstance(exc.value, p.GovernmentDetailsRequired)


def test_current_announcements_use_polish_day_after_utc_midnight_boundary():
    obj = make_coordinator()
    previous_day = ARCHIVE.replace('11 grudnia', '10 grudnia')
    complete_current = LISTING.replace('6,99.', '6,99 zł/l.')
    obj._async_fetch_text = AsyncMock(return_value=previous_day + complete_current)
    clock = obj._async_update_data.__func__.__globals__['dt_util']
    with patch.object(clock, 'utcnow', return_value=datetime(2026, 12, 10, 23, 30, tzinfo=timezone.utc)):
        data = asyncio.run(obj._async_update_data())
    assert data['ok']
    assert [r['valid_from'] for r in data['records']] == ['2026-12-11']
    assert obj._async_fetch_text.await_count == 1


def test_repeated_fetch_updates_check_time_but_not_observed_change_time():
    obj = make_coordinator('market')
    obj._async_fetch = AsyncMock(return_value={'prices': {'pb': {'avg': 5.99}}})
    clock = obj._async_update_data.__func__.__globals__['dt_util']
    with patch.object(clock, 'utcnow', return_value=NOW):
        first = asyncio.run(obj._async_update_data())
    with patch.object(clock, 'utcnow', return_value=NOW + timedelta(hours=1)):
        second = asyncio.run(obj._async_update_data())
    assert second['last_success'] != first['last_success']
    assert second['last_data_change'] == first['last_data_change']
    assert second['next_attempt'] == (NOW + timedelta(hours=2)).isoformat()
    obj._async_fetch.return_value = {'prices': {'pb': {'avg': 6.01}}}
    with patch.object(clock, 'utcnow', return_value=NOW + timedelta(hours=2)):
        changed = asyncio.run(obj._async_update_data())
    assert changed['last_data_change'] == changed['last_success']
    assert changed['last_data_change'] != first['last_data_change']


def test_error_preserves_check_and_change_times_and_sets_actual_retry_schedule():
    obj = make_coordinator('market')
    obj._async_fetch = AsyncMock(return_value={'prices': {'pb': {'avg': 5.99}}})
    clock = obj._async_update_data.__func__.__globals__['dt_util']
    with patch.object(clock, 'utcnow', return_value=NOW):
        good = asyncio.run(obj._async_update_data())
    obj._async_fetch.side_effect = aiohttp.ClientConnectionError('offline')
    with patch.object(clock, 'utcnow', return_value=NOW + timedelta(hours=1)), patch('asyncio.sleep', new_callable=AsyncMock):
        failed = asyncio.run(obj._async_update_data())
    assert failed['last_success'] == good['last_success']
    assert failed['last_data_change'] == good['last_data_change']
    assert failed['next_attempt'] == (NOW + timedelta(hours=1, minutes=5)).isoformat()


def test_observed_change_time_survives_reload_from_saved_snapshot():
    obj = make_coordinator('market')
    obj.snapshot = {'prices': {'pb': {'avg': 5.99}},
                    'last_success': (NOW - timedelta(hours=1)).isoformat(),
                    'last_data_change': (NOW - timedelta(days=1)).isoformat()}
    obj._async_fetch = AsyncMock(return_value={'prices': {'pb': {'avg': 5.99}}})
    clock = obj._async_update_data.__func__.__globals__['dt_util']
    with patch.object(clock, 'utcnow', return_value=NOW):
        result = asyncio.run(obj._async_update_data())
    assert result['last_data_change'] == (NOW - timedelta(days=1)).isoformat()
    assert obj.store.saved['last_data_change'] == result['last_data_change']
