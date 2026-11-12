"""Tuya Vacuum (Full) integration."""

from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .const import DOMAIN
from .coordinator import TuyaPositionCoordinator, TuyaVacuumCoordinator
from .services import async_register_services

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [Platform.CAMERA, Platform.BINARY_SENSOR, Platform.SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Tuya Vacuum (Full) from a config entry."""
    hass.data.setdefault(DOMAIN, {})

    # 1. Initialize coordinators
    map_coordinator = TuyaVacuumCoordinator(hass, entry)
    position_coordinator = TuyaPositionCoordinator(
        hass, map_coordinator.api, entry.data["device_id"])

    # 2. Perform first refresh
    await map_coordinator.async_config_entry_first_refresh()
    await position_coordinator.async_config_entry_first_refresh()

    # 3. Store in hass.data
    hass.data[DOMAIN][entry.entry_id] = {
        "map_coordinator": map_coordinator,
        "position_coordinator": position_coordinator,
        "api": map_coordinator.api,
    }

    # 4. Forward platforms
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    # 5. Register services
    async_register_services(hass, entry, map_coordinator.api, map_coordinator)

    # 6. Set up options listener
    entry.async_on_unload(entry.add_update_listener(async_reload_entry))

    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        hass.data[DOMAIN].pop(entry.entry_id)
    return unload_ok


async def async_reload_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload config entry when options change."""
    await hass.config_entries.async_reload(entry.entry_id)
