"""Services for Tuya Vacuum (Full).

All service handlers resolve the API lazily from hass.data so they keep working
across config-entry reloads and never touch entry.runtime_data (not available
on older ConfigEntry implementations).
"""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

SERVICE_START_CLEAN = "start_clean"
SERVICE_STOP_CLEAN = "stop_clean"
SERVICE_PAUSE_CLEAN = "pause_clean"
SERVICE_RESUME_CLEAN = "resume_clean"
SERVICE_LOCATE = "locate"
SERVICE_UPLOAD_MAP = "upload_map"
SERVICE_EDIT_MAP = "edit_map"

_ALL_SERVICES = (
    SERVICE_START_CLEAN,
    SERVICE_STOP_CLEAN,
    SERVICE_PAUSE_CLEAN,
    SERVICE_RESUME_CLEAN,
    SERVICE_LOCATE,
    SERVICE_UPLOAD_MAP,
    SERVICE_EDIT_MAP,
)


def _api_for(hass: HomeAssistant, entry: ConfigEntry):
    """Return the API instance for this entry, or None."""
    return (hass.data.get(DOMAIN, {}).get(entry.entry_id) or {}).get("api")


async def _send(hass: HomeAssistant, entry: ConfigEntry, code: str, value: Any) -> bool:
    api = _api_for(hass, entry)
    if api is None:
        _LOGGER.error("Tuya API not initialised; cannot send %s", code)
        return False
    try:
        await api.send_command({"code": code, "value": value})
        return True
    except Exception as exc:  # noqa: BLE001
        _LOGGER.error("Command %s failed: %s", code, exc)
        return False


async def async_setup_services(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Register all integration services (idempotent)."""
    if hass.services.has_service(DOMAIN, SERVICE_START_CLEAN):
        return

    async def handle_start(call: ServiceCall) -> None:
        await _send(hass, entry, "start_clean", True)

    async def handle_stop(call: ServiceCall) -> None:
        await _send(hass, entry, "stop_clean", True)

    async def handle_pause(call: ServiceCall) -> None:
        await _send(hass, entry, "pause_clean", True)

    async def handle_resume(call: ServiceCall) -> None:
        await _send(hass, entry, "resume_clean", True)

    async def handle_locate(call: ServiceCall) -> None:
        await _send(hass, entry, "locate", True)

    async def handle_upload(call: ServiceCall) -> None:
        _LOGGER.warning("upload_map is not implemented yet")
        return

    async def handle_edit(call: ServiceCall) -> None:
        _LOGGER.warning("edit_map is not implemented yet")
        return

    handlers = {
        SERVICE_START_CLEAN: handle_start,
        SERVICE_STOP_CLEAN: handle_stop,
        SERVICE_PAUSE_CLEAN: handle_pause,
        SERVICE_RESUME_CLEAN: handle_resume,
        SERVICE_LOCATE: handle_locate,
        SERVICE_UPLOAD_MAP: handle_upload,
        SERVICE_EDIT_MAP: handle_edit,
    }
    for name, handler in handlers.items():
        hass.services.async_register(DOMAIN, name, handler)


async def async_unload_services(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Remove services only when no other entry of this domain remains."""
    other_entries = [
        e for e in hass.config_entries.async_entries(DOMAIN) if e.entry_id != entry.entry_id
    ]
    if other_entries:
        return
    for name in _ALL_SERVICES:
        if hass.services.has_service(DOMAIN, name):
            hass.services.async_remove(DOMAIN, name)
