"""Home Assistant services for Tuya Vacuum (Full)."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import voluptuous as vol
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv

from .api import TuyaCloudAPI, TuyaError, bitmap_from_png, encode_map, render_png
from .const import (
    ATTR_ERASE,
    ATTR_FILE_PATH,
    ATTR_INTERACTIVE,
    ATTR_MERGE_ROOMS,
    ATTR_RENAME_ROOM,
    ATTR_ROOM_IDS,
    ATTR_UPLOAD_TO_CLOUD,
    ATTR_WALLS,
    DOMAIN,
    SERVICE_EDIT_MAP,
    SERVICE_LOCATE,
    SERVICE_PAUSE_CLEAN,
    SERVICE_RESUME_CLEAN,
    SERVICE_START_CLEAN,
    SERVICE_STOP_CLEAN,
    SERVICE_UPLOAD_MAP,
)
from .coordinator import TuyaVacuumCoordinator
from .map_editor import edit_map_image

_LOGGER = logging.getLogger(__name__)

# --- Schemas -----------------------------------------------------------------
START_CLEAN_SCHEMA = vol.Schema({
    vol.Optional(ATTR_ROOM_IDS): vol.All(cv.ensure_list, [vol.Coerce(int)]),
})

SIMPLE_SCHEMA = vol.Schema({})

UPLOAD_MAP_SCHEMA = vol.Schema({
    vol.Required(ATTR_FILE_PATH): cv.string,
    vol.Optional(ATTR_UPLOAD_TO_CLOUD, default=False): cv.boolean,
})

EDIT_MAP_SCHEMA = vol.Schema({
    vol.Optional(ATTR_WALLS): vol.All(
        cv.ensure_list,
        [vol.All(cv.ensure_list, [vol.Coerce(int), vol.Coerce(int)])]),
    vol.Optional(ATTR_ERASE): vol.All(
        cv.ensure_list,
        [vol.All(cv.ensure_list, [vol.Coerce(int), vol.Coerce(int)])]),
    vol.Optional(ATTR_RENAME_ROOM): vol.All(
        cv.ensure_list,
        [vol.All(cv.ensure_list, [vol.Coerce(int), cv.string])]),
    vol.Optional(ATTR_MERGE_ROOMS): vol.All(
        cv.ensure_list, [vol.Coerce(int)]),
    vol.Optional(ATTR_INTERACTIVE, default=False): cv.boolean,
})


# --- Helpers -----------------------------------------------------------------
def _entry_ctx(hass: HomeAssistant, call: ServiceCall) -> tuple[
        TuyaCloudAPI, TuyaVacuumCoordinator, str]:
    entries = hass.data.get(DOMAIN, {})
    if not entries:
        raise ServiceValidationError(
            "Tuya Vacuum (Full) is not configured; add the integration first")
    first = next(iter(entries.values()))
    return first["api"], first["map_coordinator"], first["map_coordinator"]._device_id


async def _send(api: TuyaCloudAPI, device_id: str,
                commands: list[dict], call: ServiceCall) -> None:
    try:
        result = await api.send_command(device_id, {"commands": commands})
    except TuyaError as err:
        raise HomeAssistantError(
            f"Tuya command failed [{err.code}]: {err.message}") from err
    _LOGGER.debug("Service %s result: %s", call.service, result)


# --- Registration ------------------------------------------------------------
def async_register_services(
        hass: HomeAssistant,
        entry,
        api: TuyaCloudAPI,
        map_coordinator: TuyaVacuumCoordinator) -> None:
    """Register all integration services."""
    device_id = entry.data["device_id"]

    async def async_start_clean(call: ServiceCall) -> None:
        room_ids = call.data.get(ATTR_ROOM_IDS)
        value: Any = {"room_ids": room_ids} if room_ids else True
        await _send(api, device_id,
                    [{"code": "start", "value": value}], call)

    async def async_stop_clean(call: ServiceCall) -> None:
        await _send(api, device_id, [{"code": "stop", "value": True}], call)

    async def async_pause_clean(call: ServiceCall) -> None:
        await _send(api, device_id, [{"code": "pause", "value": True}], call)

    async def async_resume_clean(call: ServiceCall) -> None:
        await _send(api, device_id,
                    [{"code": "resume", "value": True}], call)

    async def async_locate(call: ServiceCall) -> None:
        await _send(api, device_id, [{"code": "locate", "value": True}], call)

    async def async_upload_map(call: ServiceCall) -> dict[str, Any]:
        file_path = call.data[ATTR_FILE_PATH]
        to_cloud = call.data[ATTR_UPLOAD_TO_CLOUD]
        path = Path(hass.config.path(file_path))
        if not path.is_file():
            raise ServiceValidationError(f"File not found: {path}")
        if to_cloud:
            # Upload the raw file to the Tuya cloud as a user map.
            # Endpoint: /v1.0/users/sweepers/file/{device_id}/upload
            # (best-effort; failure is reported as HomeAssistantError)
            try:
                await api.api(
                    f"/v1.0/users/sweepers/file/{device_id}/upload",
                    {"name": path.name})
            except TuyaError as err:
                raise HomeAssistantError(
                    f"Cloud upload failed [{err.code}]: {err.message}") from err
        else:
            # Store locally in the archive directory.
            dest = map_coordinator.archive_dir / f"upload_{path.name}"
            dest.write_bytes(path.read_bytes())
            _LOGGER.info("Stored uploaded map locally at %s", dest)
        return {"stored_path": str(map_coordinator.archive_dir / path.name)}

    async def async_edit_map(call: ServiceCall) -> dict[str, Any]:
        latest = map_coordinator.latest
        if latest is None:
            raise ServiceValidationError(
                "No map available yet; wait for the first archive refresh")
        png_path, _json = map_coordinator.archive_paths(latest.record_id)
        png_bytes = png_path.read_bytes()
        result = edit_map_image(
            png_bytes,
            latest.width,
            latest.height,
            walls=call.data.get(ATTR_WALLS),
            erase=call.data.get(ATTR_ERASE),
            rename_room=call.data.get(ATTR_RENAME_ROOM),
            merge_rooms=call.data.get(ATTR_MERGE_ROOMS),
            output_dir=str(map_coordinator.archive_dir),
        )
        if result.get("error"):
            raise HomeAssistantError(result["error"])
        # Re-encode the edited PNG into the Tuya format next to the original.
        edited_png = Path(result["edited_png"]).read_bytes()
        bitmap = bitmap_from_png(edited_png, latest.width, latest.height)
        tuya_bytes = encode_map(
            bitmap, latest.width, latest.height, latest.rooms,
            latest.origin, latest.charger, latest.lz4_offset)
        reencoded_path = map_coordinator.archive_dir / \
            f"{latest.record_id}_edited.tuya"
        reencoded_path.write_bytes(tuya_bytes)
        _LOGGER.info("Edited map saved: %s (re-encoded: %s)",
                     result["edited_png"], reencoded_path)
        return {
            "edited_png": result["edited_png"],
            "reencoded_tuya": str(reencoded_path),
            "rooms": result.get("rooms", []),
        }

    hass.services.async_register(
        DOMAIN, SERVICE_START_CLEAN, async_start_clean, schema=START_CLEAN_SCHEMA)
    hass.services.async_register(
        DOMAIN, SERVICE_STOP_CLEAN, async_stop_clean, schema=SIMPLE_SCHEMA)
    hass.services.async_register(
        DOMAIN, SERVICE_PAUSE_CLEAN, async_pause_clean, schema=SIMPLE_SCHEMA)
    hass.services.async_register(
        DOMAIN, SERVICE_RESUME_CLEAN, async_resume_clean, schema=SIMPLE_SCHEMA)
    hass.services.async_register(
        DOMAIN, SERVICE_LOCATE, async_locate, schema=SIMPLE_SCHEMA)
    hass.services.async_register(
        DOMAIN, SERVICE_UPLOAD_MAP, async_upload_map,
        schema=UPLOAD_MAP_SCHEMA, supports_response=SupportsResponse.OPTIONAL)
    hass.services.async_register(
        DOMAIN, SERVICE_EDIT_MAP, async_edit_map,
        schema=EDIT_MAP_SCHEMA, supports_response=SupportsResponse.OPTIONAL)
