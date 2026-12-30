"""Restore cached data on startup and fetch only on the daily schedule or manually."""
from datetime import timedelta
from functools import partial
from zoneinfo import ZoneInfo
import logging
import aiohttp
import asyncio
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_track_point_in_utc_time
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util
from .parser import GOV_URL, MARKET_URL, GovernmentDetailsRequired, parse_government, parse_market
from .freshness import retry_after_seconds, updated_snapshot, usable_snapshot
from .schedule import next_daily_fetch

_LOGGER = logging.getLogger(__name__)


class FuelCoordinator(DataUpdateCoordinator):
    def __init__(self, hass, entry, source):
        super().__init__(hass, _LOGGER, name=f'Poland fuel prices {source}',
                         config_entry=entry, update_interval=None)
        self.source = source
        self.url = GOV_URL if source == 'government' else MARKET_URL
        self.parser = parse_government if source == 'government' else parse_market
        self.store = Store(hass, 1, f'poland_fuel_prices.{source}')
        self.snapshot = {}
        self._not_before = None
        self._daily_unsub = None
        self._scheduler_active = False
        entry.async_on_unload(self._cancel_daily_schedule)

    async def async_restore_cached_data(self):
        """Starting HA never causes an additional network fetch."""
        cached = await self.store.async_load()
        outcome = {}
        if isinstance(cached, dict):
            if isinstance(cached.get('snapshot'), dict):
                self.snapshot = cached['snapshot']
                outcome = cached.get('outcome') or {}
                try:
                    value = datetime_from_iso(cached.get('not_before'))
                    self._not_before = value
                except (TypeError, ValueError):
                    pass
            else:
                self.snapshot = cached  # Preserve pre-2.0.6 cached prices.
        valid = usable_snapshot(self.snapshot, dt_util.utcnow())
        data = {**self.snapshot, **outcome, 'ok': valid and outcome.get('last_error') is None,
                'cached': True, 'awaiting_schedule': not self.snapshot and not outcome,
                'next_attempt': next_daily_fetch(dt_util.utcnow(), self._not_before).isoformat()}
        self.async_set_updated_data(data)

    def async_start_daily_schedule(self):
        self._scheduler_active = True
        self._plan_daily_schedule()

    def _cancel_daily_schedule(self):
        self._scheduler_active = False
        if self._daily_unsub is not None:
            self._daily_unsub()
            self._daily_unsub = None

    def _plan_daily_schedule(self):
        if not getattr(self, '_scheduler_active', False):
            return
        if self._daily_unsub is not None:
            self._daily_unsub()
        when = next_daily_fetch(dt_util.utcnow(), getattr(self, '_not_before', None))
        self._daily_unsub = async_track_point_in_utc_time(self.hass, self._async_daily_refresh, when)

    async def _async_daily_refresh(self, now):
        self._daily_unsub = None
        await self.async_request_refresh()

    async def _async_update_data(self):
        attempted = dt_util.utcnow().isoformat()
        self._not_before = None
        try:
            parsed = await self._async_fetch()
            self.snapshot = updated_snapshot(parsed, self.snapshot, dt_util.utcnow().isoformat())
            outcome = {'last_attempt': attempted, 'last_error': None}
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            if isinstance(err, aiohttp.ClientResponseError):
                seconds = retry_after_seconds((err.headers or {}).get('Retry-After'), dt_util.utcnow())
                if seconds is not None:
                    self._not_before = dt_util.utcnow() + timedelta(seconds=seconds)
            _LOGGER.warning('Cannot refresh %s fuel prices: %s', self.source, err)
            outcome = {'last_attempt': attempted, 'last_error': str(err)}
        # Persist failed attempts too, without advancing last_success.
        try:
            await self.store.async_save({'snapshot': self.snapshot, 'outcome': outcome,
                                         'not_before': self._not_before.isoformat() if self._not_before else None})
        finally:
            self._plan_daily_schedule()
        return {**self.snapshot, **outcome, 'ok': outcome['last_error'] is None,
                'cached': outcome['last_error'] is not None, 'awaiting_schedule': False,
                'next_attempt': next_daily_fetch(dt_util.utcnow(), self._not_before).isoformat()}

    async def _async_fetch(self):
        html = await self._async_fetch_text(self.url)
        parser = self.parser
        today = dt_util.utcnow().astimezone(ZoneInfo('Europe/Warsaw')).date()
        if parser is parse_government:
            parser = partial(parse_government, today=today)
        try:
            return await self.hass.async_add_executor_job(parser, html)
        except GovernmentDetailsRequired as err:
            if self.source != 'government' or len(err.urls) > 10:
                raise ValueError('Unexpected number of incomplete announcements') from err
            pages = await asyncio.gather(*(self._async_fetch_text(url) for url in err.urls))
            parser = partial(parse_government, details=dict(zip(err.urls, pages)), today=today)
            return await self.hass.async_add_executor_job(parser, html)

    async def _async_fetch_text(self, url):
        async with async_get_clientsession(self.hass).get(
            url, timeout=aiohttp.ClientTimeout(total=30),
            headers={'User-Agent': 'HomeAssistant-PolandFuelPrices/2.0.6'},
        ) as response:
            response.raise_for_status()
            return await response.text()


def datetime_from_iso(value):
    from datetime import datetime
    if value is None:
        return None
    result = datetime.fromisoformat(value)
    if result.tzinfo is None:
        raise ValueError('Retry time must have a timezone')
    return result
