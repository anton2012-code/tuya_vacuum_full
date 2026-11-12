"""Position sensor for Tuya Vacuum (Full)."""
from __future__ import annotations

import logging
from homeassistant.components.sensor import SensorEntity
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
    async_add_entities([TuyaVacuumPositionSensor(coordinator)])


class TuyaVacuumPositionSensor(SensorEntity):
    """Sensor reporting vacuum X/Y coordinates and heading."""

    def __init__(self, coordinator: TuyaVacuumCoordinator) -> None:
        self._coordinator = coordinator
        self._attr_name = "Tuya Vacuum Position"
        self._attr_unique_id = f"{coordinator.device_id}_position"
        self._attr_icon = "mdi:crosshairs-gps"
        coordinator.async_add_listener(self._handle_coordinator_update)

    def _handle_coordinator_update(self) -> None:
        self.async_write_ha_state()

    @property
    def native_value(self) -> str:
        data = self._coordinator.data or {}
        pos = data.get("position", {})
        x = pos.get("x")
        y = pos.get("y")
        heading = pos.get("heading")
        if x is None or y is None:
            return "неизвестно"
        return f"X:{x} Y:{y} H:{heading if heading is not None else 0}°"

    @property
    def extra_state_attributes(self) -> dict:
        pos = (self._coordinator.data or {}).get("position", {})
        return {
            "x": pos.get("x"),
            "y": pos.get("y"),
            "heading": pos.get("heading"),
        }