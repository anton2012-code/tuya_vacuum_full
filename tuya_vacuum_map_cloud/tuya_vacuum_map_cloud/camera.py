"""Camera platform: latest cloud map snapshot."""

from __future__ import annotations

from homeassistant.components.camera import Camera
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_DEVICE_ID, DOMAIN
from .coordinator import TuyaMapCoordinator


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry,
                            async_add_entities: AddEntitiesCallback) -> None:
    coordinator: TuyaMapCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([TuyaMapCamera(coordinator, entry)])


class TuyaMapCamera(CoordinatorEntity[TuyaMapCoordinator], Camera):
    _attr_translation_key = "map"
    _attr_has_entity_name = True

    def __init__(self, coordinator: TuyaMapCoordinator, entry: ConfigEntry) -> None:
        CoordinatorEntity.__init__(self, coordinator)
        Camera.__init__(self)
        device_id = entry.data[CONF_DEVICE_ID]
        self._attr_unique_id = f"{device_id}_map"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, device_id)},
            name=entry.title,
            manufacturer="Tuya",
            model="Robot vacuum (cloud map)",
        )
        self.content_type = "image/png"

    async def async_camera_image(self, width: int | None = None,
                                 height: int | None = None) -> bytes | None:
        data = self.coordinator.data
        return data.image if data else None

    @property
    def extra_state_attributes(self) -> dict:
        data = self.coordinator.data
        if not data:
            return {}
        return {
            "record_id": data.record_id,
            "record_time": data.record_time,
            "map_width": data.width,
            "map_height": data.height,
            "origin": list(data.origin),
            "charger": list(data.charger),
            "rooms": [room["name"] for room in data.rooms],
        }