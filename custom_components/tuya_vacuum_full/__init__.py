"""Tuya Vacuum (Full) integration."""
from __future__ import annotations

import logging
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from .const import DOMAIN
from .api import TuyaVacuumApi
from .coordinator import TuyaVacuumCoordinator

_LOGGER = logging.getLogger(__name__)
PLATFORMS = ["camera", "binary_sensor", "position_sensor"]

async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    return True

async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    api = TuyaVacuumApi(entry.data["client_id"], entry.data["client_secret"], entry.data["region"], entry.data["device_id"])
    try:
        await api.async_authenticate()
    except Exception:
        await api.close()
        raise
    coordinator = TuyaVacuumCoordinator(hass, api, entry.data["device_id"])
    await coordinator.async_config_entry_first_refresh()
    await coordinator.async_fetch_map_archive()
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = {"api": api, "coordinator": coordinator}
    # expose API via entry.runtime_data for services
    entry.runtime_data = type('RuntimeData', (), {})()
    entry.runtime_data.api = api
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    from .services import async_setup_services
    await async_setup_services(hass, entry)
    return True

async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    runtime = hass.data[DOMAIN].pop(entry.entry_id)
    await runtime["api"].close()
    from .services import async_unload_services
    await async_unload_services(hass, entry)
    return True
