"""Services for Tuya Vacuum (Full)."""
from __future__ import annotations

import logging
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse
from homeassistant.config_entries import ConfigEntry
from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

# Service names (these will be registered as tuya_vacuum_full.<name>)
SERVICE_START_CLEAN = "start_clean"
SERVICE_STOP_CLEAN = "stop_clean"
SERVICE_PAUSE_CLEAN = "pause_clean"
SERVICE_RESUME_CLEAN = "resume_clean"
SERVICE_LOCATE = "locate"
SERVICE_UPLOAD_MAP = "upload_map"
SERVICE_EDIT_MAP = "edit_map"


async def async_setup_services(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Register services for the integration."""
    runtime = hass.data[DOMAIN].get(entry.entry_id, {})
    api = runtime.get("api")

    async def async_handle_start_clean(call: ServiceCall) -> ServiceResponse:
        api = hass.data[DOMAIN].get(entry.entry_id, {}).get("api")
        if api:
            await api.send_command({"code": "start_clean", "value": True})
        return {"success": True}

    async def async_handle_stop_clean(call: ServiceCall) -> ServiceResponse:
        api = hass.data[DOMAIN].get(entry.entry_id, {}).get("api")
        if api:
            await api.send_command({"code": "stop_clean", "value": True})
        return {"success": True}

    async def async_handle_pause_clean(call: ServiceCall) -> ServiceResponse:
        api = hass.data[DOMAIN].get(entry.entry_id, {}).get("api")
        if api:
            await api.send_command({"code": "pause_clean", "value": True})
        return {"success": True}

    async def async_handle_resume_clean(call: ServiceCall) -> ServiceResponse:
        api = hass.data[DOMAIN].get(entry.entry_id, {}).get("api")
        if api:
            await api.send_command({"code": "resume_clean", "value": True})
        return {"success": True}

    async def async_handle_locate(call: ServiceCall) -> ServiceResponse:
        api = hass.data[DOMAIN].get(entry.entry_id, {}).get("api")
        if api:
            await api.send_command({"code": "find_me", "value": True})
        return {"success": True}

    async def async_handle_upload_map(call: ServiceCall) -> ServiceResponse:
        # Placeholder – real implementation would accept an upload file.
        return {"success": False, "message": "Not implemented"}

    async def async_handle_edit_map(call: ServiceCall) -> ServiceResponse:
        # Placeholder – real implementation would open map editor
        return {"success": False, "message": "Not implemented"}

    hass.services.async_register(DOMAIN, SERVICE_START_CLEAN, async_handle_start_clean)
    hass.services.async_register(DOMAIN, SERVICE_STOP_CLEAN, async_handle_stop_clean)
    hass.services.async_register(DOMAIN, SERVICE_PAUSE_CLEAN, async_handle_pause_clean)
    hass.services.async_register(DOMAIN, SERVICE_RESUME_CLEAN, async_handle_resume_clean)
    hass.services.async_register(DOMAIN, SERVICE_LOCATE, async_handle_locate)
    hass.services.async_register(DOMAIN, SERVICE_UPLOAD_MAP, async_handle_upload_map)
    hass.services.async_register(DOMAIN, SERVICE_EDIT_MAP, async_handle_edit_map)


async def async_unload_services(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Unregister services."""
    hass.services.async_remove(DOMAIN, "start_clean")
    hass.services.async_remove(DOMAIN, "stop_clean")
    hass.services.async_remove(DOMAIN, "pause_clean")
    hass.services.async_remove(DOMAIN, "resume_clean")
    hass.services.async_remove(DOMAIN, "locate")
    hass.services.async_remove(DOMAIN, "upload_map")
    hass.services.async_remove(DOMAIN, "edit_map")