"""Camera entity for Tuya Vacuum map."""
from __future__ import annotations

from homeassistant.components.camera import Camera

from .coordinator import TuyaVacuumCoordinator


async def async_setup_entry(hass, entry, async_add_entities):
    """Set up the Tuya Vacuum Map camera."""
    coordinator = hass.data["tuya_vacuum_full"][entry.entry_id]["coordinator"]
    async_add_entities([TuyaVacuumMapCamera(coordinator)])


class TuyaVacuumMapCamera(Camera):
    """Camera entity that shows the latest vacuum map image."""

    def __init__(self, coordinator: TuyaVacuumCoordinator) -> None:
        """Initialize the camera entity."""
        super().__init__()
        self._coordinator = coordinator
        self._attr_name = "Tuya Vacuum Map"
        self._attr_unique_id = f"{coordinator.device_id}_map"

    async def async_camera_image(self) -> bytes | None:
        """Return the most recent map image as PNG bytes."""
        return self._coordinator.latest_map_bytes
