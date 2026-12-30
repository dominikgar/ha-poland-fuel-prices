"""Daily-only networking, DST, restart cache restoration and persisted failures."""
import asyncio
from datetime import datetime, timedelta, timezone
import importlib.util
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import aiohttp
import pytest
from test_freshness import ROOT, load_coordinator, Hass, Store

spec = importlib.util.spec_from_file_location('daily_schedule', ROOT / 'schedule.py')
schedule = importlib.util.module_from_spec(spec)
spec.loader.exec_module(schedule)
NOW = datetime(2026, 12, 29, 10, tzinfo=timezone.utc)


@pytest.mark.parametrize('now,expected', [
    ('2026-12-29T10:00:00+00:00','2026-12-29T17:00:00+00:00'),
    ('2026-12-29T17:00:00+00:00','2026-12-30T17:00:00+00:00'),
    ('2026-12-29T18:00:00+00:00','2026-12-30T17:00:00+00:00'),
    ('2026-07-01T10:00:00+00:00','2026-07-01T16:00:00+00:00'),
    ('2026-12-31T18:00:00+00:00','2027-01-01T17:00:00+00:00'),
])
def test_fetch_is_anchored_to_polish_18_not_startup_time(now, expected):
    assert schedule.next_daily_fetch(datetime.fromisoformat(now)).isoformat() == expected


@pytest.mark.parametrize('now,hours', [('2027-03-27T17:00:00+00:00',23),
                                      ('2027-10-30T16:00:00+00:00',25)])
def test_dst_still_means_one_local_fetch_per_calendar_day(now, hours):
    current = datetime.fromisoformat(now)
    assert schedule.next_daily_fetch(current) - current == timedelta(hours=hours)


def test_retry_after_may_skip_daily_slot_but_never_add_extra_attempt():
    assert schedule.next_daily_fetch(NOW, NOW + timedelta(hours=32)).isoformat() == '2026-12-31T17:00:00+00:00'


def coordinator(cached):
    obj = object.__new__(load_coordinator())
    obj.hass = Hass()
    obj.source = 'market'
    obj.snapshot = {}
    obj._not_before = None
    obj._daily_unsub = None
    obj._scheduler_active = False
    obj.store = Store()
    obj.store.loaded = cached
    obj._async_fetch = AsyncMock(return_value={'prices': {'pb': {'avg': 5.99}}})
    obj.async_set_updated_data = lambda data: setattr(obj, 'data', data)
    return obj


def test_restart_restores_legacy_cache_without_any_network_fetch():
    cached = {'prices': {'pb': {'avg': 5.99}}, 'last_success': (NOW-timedelta(hours=17)).isoformat()}
    obj = coordinator(cached)
    clock = obj.async_restore_cached_data.__func__.__globals__['dt_util']
    with patch.object(clock,'utcnow',return_value=NOW):
        asyncio.run(obj.async_restore_cached_data())
    obj._async_fetch.assert_not_awaited()
    assert obj.data['last_success'] == cached['last_success']
    assert obj.data['ok'] and obj.data['cached']
    assert obj.data['next_attempt'] == '2026-12-29T17:00:00+00:00'


def test_empty_startup_waits_until_scheduled_fetch():
    obj = coordinator(None)
    asyncio.run(obj.async_restore_cached_data())
    obj._async_fetch.assert_not_awaited()
    assert obj.data['awaiting_schedule'] and not obj.data['ok']


def test_failed_attempt_and_server_delay_survive_restart_without_retry():
    cached={'snapshot':{'prices':{'pb':{'avg':5.99}},'last_success':(NOW-timedelta(hours=20)).isoformat()},
            'outcome':{'last_attempt':(NOW-timedelta(hours=1)).isoformat(),'last_error':'maintenance'},
            'not_before':'2026-12-31T10:00:00+00:00'}
    obj=coordinator(cached)
    clock=obj.async_restore_cached_data.__func__.__globals__['dt_util']
    with patch.object(clock,'utcnow',return_value=NOW):
        asyncio.run(obj.async_restore_cached_data())
    assert obj.data['last_error']=='maintenance'
    assert obj.data['last_attempt']==cached['outcome']['last_attempt']
    assert obj.data['next_attempt']=='2026-12-31T17:00:00+00:00'
    obj._async_fetch.assert_not_awaited()


def test_scheduled_callback_fetches_once_and_schedules_next_day():
    obj=coordinator(None)
    clock=obj._async_update_data.__func__.__globals__['dt_util']
    scheduler=Mock(return_value=Mock())
    async def refresh():
        obj.data=await obj._async_update_data()
    obj.async_request_refresh=refresh
    with patch.dict(obj._plan_daily_schedule.__func__.__globals__,{'async_track_point_in_utc_time':scheduler}):
        with patch.object(clock,'utcnow',return_value=NOW):
            obj.async_start_daily_schedule()
        assert scheduler.call_args.args[2].isoformat()=='2026-12-29T17:00:00+00:00'
        obj._async_fetch.assert_not_awaited()
        due=NOW.replace(hour=17,second=1)
        with patch.object(clock,'utcnow',return_value=due):
            asyncio.run(obj._async_daily_refresh(due))
        obj._async_fetch.assert_awaited_once()
        assert scheduler.call_args.args[2].isoformat()=='2026-12-30T17:00:00+00:00'
        obj._cancel_daily_schedule()
        assert not obj._scheduler_active


def test_daily_network_failure_does_not_run_quick_retries():
    obj=coordinator(None)
    obj._async_fetch.side_effect=aiohttp.ClientConnectionError('offline')
    clock=obj._async_update_data.__func__.__globals__['dt_util']
    with patch.object(clock,'utcnow',return_value=NOW.replace(hour=17,second=1)):
        data=asyncio.run(obj._async_update_data())
    obj._async_fetch.assert_awaited_once()
    assert data['next_attempt']=='2026-12-30T17:00:00+00:00'
    assert data['last_error']=='offline'
    assert obj.store.saved['outcome']['last_error']=='offline'


def test_entry_startup_and_midnight_never_fetch_from_network():
    import sys, types
    from unittest.mock import patch
    calls=[]; midnight=[]
    class FakeCoordinator:
        def __init__(self,hass,entry,source):
            self.source=source;calls.append(('created',source))
        async def async_restore_cached_data(self):calls.append(('restored',self.source))
        def async_start_daily_schedule(self):calls.append(('scheduled',self.source))
        def async_update_listeners(self):calls.append(('local_only',self.source))
    modules={}
    for name in ['homeassistant','homeassistant.helpers','daily_entry']:
        modules[name]=types.ModuleType(name);modules[name].__path__=[]
    modules['homeassistant.const']=types.ModuleType('homeassistant.const')
    modules['homeassistant.const'].Platform=SimpleNamespace(SENSOR='sensor',BUTTON='button')
    modules['homeassistant.helpers.event']=types.ModuleType('homeassistant.helpers.event')
    def track(hass,handler,**kwargs):
        midnight.append(handler);return lambda:None
    modules['homeassistant.helpers.event'].async_track_time_change=track
    modules['daily_entry.coordinator']=types.ModuleType('daily_entry.coordinator')
    modules['daily_entry.coordinator'].FuelCoordinator=FakeCoordinator
    with patch.dict(sys.modules,modules):
        spec=importlib.util.spec_from_file_location('daily_entry',ROOT/'__init__.py',submodule_search_locations=[str(ROOT)])
        entry_module=importlib.util.module_from_spec(spec);sys.modules['daily_entry']=entry_module;spec.loader.exec_module(entry_module)
        hass=SimpleNamespace(config_entries=SimpleNamespace(async_forward_entry_setups=AsyncMock()))
        entry=SimpleNamespace(async_on_unload=lambda fn:None)
        asyncio.run(entry_module.async_setup_entry(hass,entry))
        asyncio.run(midnight[0](NOW))
    assert calls==[('created','market'),('created','government'),('restored','market'),('restored','government'),
                  ('scheduled','market'),('scheduled','government'),('local_only','market'),('local_only','government')]
