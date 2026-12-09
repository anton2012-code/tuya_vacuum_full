"""Services for Tuya Vacuum (Full).

All handlers resolve the API lazily from hass.data so they keep working across
config-entry reloads and never touch entry.runtime_data.

DP mapping verified against the device (`/v1.2/.../specification`):
    start  -> power_go = true
    stop   -> power_go = false, pause = false
    pause  -> pause = true
    resume -> pause = false
    locate -> seek = true   (device beeps; DP self-resets)
    dock   -> switch_charge = true
"""
from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

SERVICE_START_CLEAN = "start_clean"
SERVICE_STOP_CLEAN = "stop_clean"
SERVICE_PAUSE_CLEAN = "pause_clean"
SERVICE_RESUME_CLEAN = "resume_clean"
SERVICE_LOCATE = "locate"
SERVICE_SEND_COMMAND = "send_command"

_ALL_SERVICES = (
    SERVICE_START_CLEAN,
    SERVICE_STOP_CLEAN,
    SERVICE_PAUSE_CLEAN,
    SERVICE_RESUME_CLEAN,
    SERVICE_LOCATE,
    SERVICE_SEND_COMMAND,
)


def _api_for(hass: HomeAssistant, entry: ConfigEntry):
    return (hass.data.get(DOMAIN, {}).get(entry.entry_id) or {}).get("api")


async def _send(hass: HomeAssistant, entry: ConfigEntry, **dps) -> bool:
    api = _api_for(hass, entry)
    if api is None:
        _LOGGER.error("Tuya API not initialised; cannot send %s", dps)
        return False
    try:
        r = await api._request(
            "POST",
            f"/v1.0/devices/{api.device_id}/commands",
            json_body={"commands": [{"code": k, "value": v} for k, v in dps.items()]},
        )
        if not r.get("success"):
            _LOGGER.error("Command %s rejected: %s", dps, r.get("msg"))
            return False
        return True
    except Exception as exc:  # noqa: BLE001
        _LOGGER.error("Command %s failed: %s", dps, exc)
        return False


async def async_setup_services(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Register integration services (idempotent)."""
    if hass.services.has_service(DOMAIN, SERVICE_START_CLEAN):
        return

    async def handle_start(call: ServiceCall) -> None:
        await _send(hass, entry, power_go=True)

    async def handle_stop(call: ServiceCall) -> None:
        await _send(hass, entry, power_go=False, pause=False)

    async def handle_pause(call: ServiceCall) -> None:
        await _send(hass, entry, pause=True)

    async def handle_resume(call: ServiceCall) -> None:
        await _send(hass, entry, pause=False)

    async def handle_locate(call: ServiceCall) -> None:
        await _send(hass, entry, seek=True)

    async def handle_send(call: ServiceCall) -> None:
        dps = call.data.get("dps") or {}
        if not isinstance(dps, dict) or not dps:
            _LOGGER.error("send_command requires a non-empty 'dps' mapping")
            return
        await _send(hass, entry, **dps)

    handlers = {
        SERVICE_START_CLEAN: handle_start,
        SERVICE_STOP_CLEAN: handle_stop,
        SERVICE_PAUSE_CLEAN: handle_pause,
        SERVICE_RESUME_CLEAN: handle_resume,
        SERVICE_LOCATE: handle_locate,
        SERVICE_SEND_COMMAND: handle_send,
    }
    for name, handler in handlers.items():
        hass.services.async_register(DOMAIN, name, handler)
    _LOGGER.info("Registered %d tuya_vacuum_full services", len(handlers))


async def async_unload_services(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Remove services only when no other entry of this domain remains."""
    others = [e for e in hass.config_entries.async_entries(DOMAIN)
              if e.entry_id != entry.entry_id]
    if others:
        return
    for name in _ALL_SERVICES:
        if hass.services.has_service(DOMAIN, name):
            hass.services.async_remove(DOMAIN, name)
