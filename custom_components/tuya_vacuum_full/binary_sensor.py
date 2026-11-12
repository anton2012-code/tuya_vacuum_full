"""Binary sensor: true when a valid map is available."""

from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import TuyaVacuumCoordinator


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry,
                            async_add_entities: AddEntitiesCallback) -> None:
    data = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([
        TuyaMapReadyBinarySensor(data["map_coordinator"], entry)])


class TuyaMapReadyBinarySensor(
        CoordinatorEntity[TuyaVacuumCoordinator], BinarySensorEntity):
    """On when the latest map has a decodable image."""

    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_name = "Tuya Vacuum Map Ready"

    def __init__(self, coordinator: TuyaVacuumCoordinator,
                 entry: ConfigEntry) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry.data['device_id']}_map_ready"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, entry.data["device_id"])},
            "name": "Tuya Vacuum",
            "manufacturer": "Tuvio",
            "model": "TR04MLBB",
        }

    @property
    def is_on(self) -> bool:
        latest = self.coordinator.latest
        return latest is not None and bool(latest.image) and latest.width > 0
