"""Binary sensor for Tuya Vacuum map ready status."""
from __future__ import annotations

import logging
from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from .coordinator import TuyaVacuumCoordinator

_LOGGER = logging.getLogger(__name__)

async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator = hass.data["tuya_vacuum_full"][entry.entry_id]["coordinator"]
    async_add_entities([TuyaMapReadyBinarySensor(coordinator)])


class TuyaMapReadyBinarySensor(BinarySensorEntity):
    """Binary sensor indicating if a map is available."""

    def __init__(self, coordinator: TuyaVacuumCoordinator) -> None:
        self._coordinator = coordinator
        self._attr_name = "Tuya Vacuum Map Ready"
        self._attr_unique_id = f"{coordinator.device_id}_map_ready"
        self._attr_icon = "mdi:map-check"

    @property
    def is_on(self) -> bool:
        return self._coordinator.latest_map_bytes is not None