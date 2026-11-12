"""Coordinators: map archive + 10s vacuum position polling."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import (
    DataUpdateCoordinator,
    UpdateFailed,
)

from .api import TuyaCloudAPI, TuyaError, VacuumMap
from .const import (
    CONF_CLIENT_ID,
    CONF_CLIENT_SECRET,
    CONF_DEVICE_ID,
    CONF_MAP_SCALE,
    CONF_REGION,
    DEFAULT_MAP_SCALE,
    DEFAULT_REGION,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    POSITION_SCAN_INTERVAL,
    REGIONS,
)

_LOGGER = logging.getLogger(__name__)


def _to_float(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _to_int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


class TuyaVacuumCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Downloads the full map archive and stores PNG + JSON sidecars.

    Data:
        latest: VacuumMap | None
        maps: list[VacuumMap]
        archive_dir: str
    """

    def __init__(self, hass: HomeAssistant, entry) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN} maps {entry.data[CONF_DEVICE_ID]}",
            update_interval=timedelta(
                seconds=int(entry.options.get(
                    "scan_interval", DEFAULT_SCAN_INTERVAL))),
        )
        self._device_id = entry.data[CONF_DEVICE_ID]
        region = entry.data.get(CONF_REGION, DEFAULT_REGION)
        host = REGIONS.get(region, REGIONS[DEFAULT_REGION])
        self.api = TuyaCloudAPI(
            f"https://{host}",
            entry.data[CONF_CLIENT_ID],
            entry.data[CONF_CLIENT_SECRET],
            async_get_clientsession(hass),
        )
        self.scale = int(entry.options.get(
            CONF_MAP_SCALE, entry.data.get(CONF_MAP_SCALE, DEFAULT_MAP_SCALE)))
        # store maps under <config>/tuya_vacuum_full/<device_id>
        self.archive_dir = Path(hass.config.path(
            DOMAIN, entry.data[CONF_DEVICE_ID]))
        self.archive_dir.mkdir(parents=True, exist_ok=True)

    @property
    def latest(self) -> VacuumMap | None:
        return self.data.get("latest") if self.data else None

    @property
    def maps(self) -> list[VacuumMap]:
        return self.data.get("maps", []) if self.data else []

    def archive_paths(self, record_id: int) -> tuple[Path, Path]:
        return (self.archive_dir / f"{record_id}.png",
                self.archive_dir / f"{record_id}.json")

    async def _save_map_files(self, vacuum_map: VacuumMap) -> None:
        png_path, json_path = self.archive_paths(vacuum_map.record_id)
        png_path.write_bytes(vacuum_map.image)
        meta = {
            "device_id": self._device_id,
            "record_id": vacuum_map.record_id,
            "timestamp": vacuum_map.record_time,
            "map_time": datetime.fromtimestamp(
                vacuum_map.record_time).isoformat() if vacuum_map.record_time else None,
            "width": vacuum_map.width,
            "height": vacuum_map.height,
            "origin": list(vacuum_map.origin),
            "charger": list(vacuum_map.charger),
            "rooms": vacuum_map.rooms,
            "lz4_offset": vacuum_map.lz4_offset,
        }
        json_path.write_text(
            json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    async def _async_update_data(self) -> dict[str, Any]:
        try:
            maps = await self.api.fetch_map_archive(
                self._device_id, scale=self.scale)
        except TuyaError as err:
            raise UpdateFailed(str(err)) from err
        except Exception as err:  # noqa: BLE001
            raise UpdateFailed(f"Map archive update failed: {err}") from err
        for vacuum_map in maps:
            self._save_map_files(vacuum_map)
        return {"latest": maps[0], "maps": maps,
                "archive_dir": str(self.archive_dir)}


class TuyaPositionCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Polls /v1.0/devices/{device_id}/status every 10 seconds.

    Data: {"x": float|None, "y": float|None, "heading": int|None,
           "raw": list[dict]}
    """

    def __init__(self, hass: HomeAssistant, api: TuyaCloudAPI,
                 device_id: str) -> None:
        super().__init__(
            hass, _LOGGER,
            name=f"{DOMAIN} position {device_id}",
            update_interval=POSITION_SCAN_INTERVAL,
        )
        self.api = api
        self.device_id = device_id

    def _parse_status(self, status_list: list[dict]) -> dict[str, Any]:
        x = y = None
        heading = None
        for dp in status_list:
            code = dp.get("code")
            if code == "position_x":
                x = _to_float(dp.get("value"))
            elif code == "position_y":
                y = _to_float(dp.get("value"))
            elif code == "heading":
                heading = _to_int(dp.get("value"))
        return {"x": x, "y": y, "heading": heading, "raw": status_list}

    async def _async_update_data(self) -> dict[str, Any]:
        try:
            status = await self.api.get_status(self.device_id)
        except TuyaError as err:
            raise UpdateFailed(str(err)) from err
        except Exception as err:  # noqa: BLE001
            raise UpdateFailed(f"Status poll failed: {err}") from err
        return self._parse_status(status)