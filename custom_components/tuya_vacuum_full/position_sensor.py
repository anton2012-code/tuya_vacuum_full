"""Position sensor: x/y/heading polled every 10 s."""

from __future__ import annotations

from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import ATTR_HEADING, ATTR_X, ATTR_Y, CONF_TRACK_POSITION, DOMAIN
from .coordinator import TuyaPositionCoordinator


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry,
                            async_add_entities: AddEntitiesCallback) -> None:
    if not entry.data.get(CONF_TRACK_POSITION, True):
        return
    data = hass.data[DOMAIN][entry.entry_id]
    coordinator: TuyaPositionCoordinator = data["position_coordinator"]
    async_add_entities([TuyaVacuumPositionSensor(coordinator, entry)])


class TuyaVacuumPositionSensor(
        CoordinatorEntity[TuyaPositionCoordinator], SensorEntity):
    """Reports the vacuum's current position as a single state string."""

    _attr_name = "Tuya Vacuum Position"
    _attr_icon = "mdi:robot-vacuum"

    def __init__(self, coordinator: TuyaPositionCoordinator,
                 entry: ConfigEntry) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry.data['device_id']}_position"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, entry.data["device_id"])},
            "name": "Tuya Vacuum",
            "manufacturer": "Tuvio",
            "model": "TR04MLBB",
        }

    @property
    def native_value(self) -> str | None:
        data = self.coordinator.data or {}
        x, y, heading = data.get(ATTR_X), data.get(ATTR_Y), data.get(ATTR_HEADING)
        if x is None or y is None:
            return "unknown"
        if heading is not None:
            return f"x={x:.1f}, y={y:.1f}, heading={heading}°"
        return f"x={x:.1f}, y={y:.1f}"

    @property
    def extra_state_attributes(self) -> dict:
        data = self.coordinator.data or {}
        return {
            ATTR_X: data.get(ATTR_X),
            ATTR_Y: data.get(ATTR_Y),
            ATTR_HEADING: data.get(ATTR_HEADING),
        }
