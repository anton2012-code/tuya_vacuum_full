"""Camera entity showing the latest Tuya vacuum map."""
from __future__ import annotations

import logging

from homeassistant.components.camera import Camera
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
    """Set up the map camera."""
    runtime = hass.data.get(DOMAIN, {}).get(entry.entry_id, {})
    coordinator = runtime.get("coordinator")
    if coordinator is None:
        _LOGGER.error("Coordinator missing; cannot create camera")
        return
    async_add_entities([TuyaVacuumMapCamera(coordinator)])


class TuyaVacuumMapCamera(Camera):
    """Camera that serves the latest rendered map PNG."""

    _attr_name = "Tuya Vacuum Map"

    def __init__(self, coordinator: TuyaVacuumCoordinator) -> None:
        super().__init__()
        self._coordinator = coordinator
        self._attr_unique_id = f"{coordinator.device_id}_map"

    async def async_camera_image(
        self, width: int | None = None, height: int | None = None
    ) -> bytes | None:
        """Return the most recent map image as PNG bytes."""
        if self._coordinator.latest_map_bytes is None:
            try:
                await self._coordinator.async_fetch_map_archive()
            except Exception as exc:  # noqa: BLE001
                _LOGGER.debug("Map fetch failed: %s", exc)
                return None
        return self._coordinator.latest_map_bytes
