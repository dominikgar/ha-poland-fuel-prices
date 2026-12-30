"""Polish market prices and official announced fuel price limits."""
import asyncio
from homeassistant.const import Platform
from homeassistant.helpers.event import async_track_time_change
from .coordinator import FuelCoordinator

DOMAIN = 'poland_fuel_prices'
PLATFORMS = [Platform.SENSOR, Platform.BUTTON]

async def async_setup_entry(hass, entry):
    coordinators = {source: FuelCoordinator(hass, entry, source)
                    for source in ('market', 'government')}
    await asyncio.gather(*(coordinator.async_restore_cached_data()
                           for coordinator in coordinators.values()))
    entry.runtime_data = coordinators
    for coordinator in coordinators.values():
        coordinator.async_start_daily_schedule()
    # Recompute legal validity locally at midnight; never fetch at midnight.
    async def midnight(now):
        for coordinator in coordinators.values():
            coordinator.async_update_listeners()
    entry.async_on_unload(async_track_time_change(hass, midnight, hour=0, minute=0, second=5))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True

async def async_unload_entry(hass, entry):
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
