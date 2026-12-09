"""Binary sensor for Tuya Vacuum map ready status."""
from __future__ import annotations

import logging

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import TuyaVacuumCoordinator

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the map-ready binary sensor."""
    runtime = hass.data.get(DOMAIN, {}).get(entry.entry_id, {})
    coordinator = runtime.get("coordinator")
    if coordinator is None:
        _LOGGER.error("Coordinator missing; cannot create binary sensor")
        return
    async_add_entities([TuyaMapReadyBinarySensor(coordinator)])


class TuyaMapReadyBinarySensor(BinarySensorEntity):
    """Binary sensor indicating whether a map image is available."""

    _attr_name = "Tuya Vacuum Map Ready"
    _attr_icon = "mdi:map-check"

    def __init__(self, coordinator: TuyaVacuumCoordinator) -> None:
        self._coordinator = coordinator
        self._attr_unique_id = f"{coordinator.device_id}_map_ready"

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self._coordinator.async_add_listener(self._handle_update))

    def _handle_update(self) -> None:
        self.async_write_ha_state()

    @property
    def is_on(self) -> bool:
        return self._coordinator.latest_map_bytes is not None
