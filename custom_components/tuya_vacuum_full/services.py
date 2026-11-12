"""Services for Tuya Vacuum (Full)."""
from __future__ import annotations

import logging
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse
from homeassistant.config_entries import ConfigEntry
from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

SERVICE_START_CLEAN = "start_clean"
SERVICE_STOP_CLEAN = "stop_clean"
SERVICE_PAUSE_CLEAN = "pause_clean"
SERVICE_RESUME_CLEAN = "resume_clean"
SERVICE_LOCATE = "locate"
SERVICE_UPLOAD_MAP = "upload_map"
SERVICE_EDIT_MAP = "edit_map"

async def async_setup_services(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Register services for the integration."""
    runtime = entry.runtime_data if hasattr(entry, 'runtime_data') else None

    async def async_handle_start_clean(call: ServiceCall) -> ServiceResponse:
        coordinator = call.config_entry.runtime_data.coordinator if hasattr(call.config_entry, 'runtime_data') else None
        api = call.config_entry.runtime_data.api if hasattr(call.config_entry, 'runtime_data') else None
        if api:
            await api.send_command({"code": "start_clean", "value": True})
        return {"success": True}

    async def async_handle_stop_clean(call: ServiceCall) -> ServiceResponse:
        api = call.config_entry.runtime_data.api if hasattr(call.config_entry, 'runtime_data') else None
        if api:
            await api.send_command({"code": "stop_clean", "value": True})
        return {"success": True}

    async def async_handle_pause_clean(call: ServiceCall) -> ServiceResponse:
        api = call.config_entry.runtime_data.api if hasattr(call.config_entry, 'runtime_data') else None
        if api:
            await api.send_command({"code": "pause_clean", "value": True})
        return {"success": True}

    async def async_handle_resume_clean(call: ServiceCall) -> ServiceResponse:
        api = call.config_entry.runtime_data.api if hasattr(call.config_entry, 'runtime_data') else None
        if api:
            await api.send_command({"code": "resume_clean", "value": True})
        return {"success": True}

    async def async_handle_locate(call: ServiceCall) -> ServiceResponse:
        api = call.config_entry.runtime_data.api if hasattr(call.config_entry, 'runtime_data') else None
        if api:
            await api.send_command({"code": "find_me", "value": True})
        return {"success": True}

    async def async_handle_upload_map(call: ServiceCall) -> ServiceResponse:
        # This is a placeholder - actual upload would require file handling
        return {"success": False, "message": "Not implemented"}

    async def async_handle_edit_map(call: ServiceCall) -> ServiceResponse:
        # This is a placeholder for map editing
        return {"success": False, "message": "Not implemented"}

    hass.services.async_register(DOMAIN, "start_clean", async_handle_start_clean)
    hass.services.async_register(DOMAIN, "stop_clean", async_handle_stop_clean)
    hass.services.async_register(DOMAIN, "pause_clean", async_handle_pause_clean)
    hass.services.async_register(DOMAIN, "resume_clean", async_handle_resume_clean)
    hass.services.async_register(DOMAIN, "locate", async_handle_locate)
    hass.services.async_register(DOMAIN, "upload_map", async_handle_upload_map)
    hass.services.async_register(DOMAIN, "edit_map", async_handle_edit_map)

async def async_unload_services(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Unregister services."""
    hass.services.async_remove(DOMAIN, "start_clean")
    hass.services.async_remove(DOMAIN, "stop_clean")
    hass.services.async_remove(DOMAIN, "pause_clean")
    hass.services.async_remove(DOMAIN, "resume_clean")
    hass.services.async_remove(DOMAIN, "locate")
    hass.services.async_remove(DOMAIN, "upload_map")
    hass.services.async_remove(DOMAIN, "edit_map")