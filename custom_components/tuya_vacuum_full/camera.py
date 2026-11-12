"""Camera entity exposing the latest vacuum map."""

from __future__ import annotations

from homeassistant.components.camera import Camera
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import TuyaVacuumCoordinator


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry,
                            async_add_entities: AddEntitiesCallback) -> None:
    data = hass.data[DOMAIN][entry.entry_id]
    coordinator: TuyaVacuumCoordinator = data["map_coordinator"]
    async_add_entities([TuyaVacuumMapCamera(coordinator, entry)])


class TuyaVacuumMapCamera(CoordinatorEntity[TuyaVacuumCoordinator], Camera):
    """Shows the latest decoded map as a camera image."""

    _attr_name = "Tuya Vacuum Map"

    def __init__(self, coordinator: TuyaVacuumCoordinator,
                 entry: ConfigEntry) -> None:
        CoordinatorEntity.__init__(self, coordinator)
        Camera.__init__(self)
        self._attr_unique_id = f"{entry.data['device_id']}_map_camera"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, entry.data["device_id"])},
            "name": "Tuya Vacuum",
            "manufacturer": "Tuvio",
            "model": "TR04MLBB",
        }

    async def async_camera_image(
            self, width: int | None = None, height: int | None = None) -> bytes | None:
        latest = self.coordinator.latest
        if latest is None or not latest.image:
            return None
        return latest.image
