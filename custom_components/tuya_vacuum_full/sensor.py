"""Position sensor for Tuya Vacuum (Full).

The file is named sensor.py because Home Assistant resolves the "sensor"
platform to a module of that exact name.
"""
from __future__ import annotations

import logging

from homeassistant.components.sensor import SensorEntity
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
    """Set up the position sensor."""
    runtime = hass.data.get(DOMAIN, {}).get(entry.entry_id, {})
    coordinator = runtime.get("coordinator")
    if coordinator is None:
        _LOGGER.error("Coordinator missing; cannot create position sensor")
        return
    async_add_entities([TuyaVacuumPositionSensor(coordinator)])


class TuyaVacuumPositionSensor(SensorEntity):
    """Sensor reporting vacuum X/Y coordinates and heading."""

    _attr_name = "Tuya Vacuum Position"
    _attr_icon = "mdi:crosshairs-gps"

    def __init__(self, coordinator: TuyaVacuumCoordinator) -> None:
        self._coordinator = coordinator
        self._attr_unique_id = f"{coordinator.device_id}_position"

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self._coordinator.async_add_listener(self._handle_update))

    def _handle_update(self) -> None:
        self.async_write_ha_state()

    @property
    def native_value(self) -> str:
        pos = (self._coordinator.data or {}).get("position", {})
        x, y = pos.get("x"), pos.get("y")
        if x is None or y is None:
            return "unknown"
        heading = pos.get("heading")
        if heading is None:
            return f"X:{x} Y:{y}"
        return f"X:{x} Y:{y} H:{heading}°"

    @property
    def extra_state_attributes(self) -> dict:
        pos = (self._coordinator.data or {}).get("position", {})
        attrs = {
            "x": pos.get("x"),
            "y": pos.get("y"),
            "heading": pos.get("heading"),
            "source": pos.get("source"),
        }
        if pos.get("bbox"):
            attrs["bbox"] = pos["bbox"]
            attrs["units"] = "mm"
        if pos.get("points"):
            attrs["points"] = pos["points"]
        return attrs
