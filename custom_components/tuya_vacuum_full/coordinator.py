"""DataUpdateCoordinator for Tuya Vacuum (Full)."""
from __future__ import annotations

import asyncio
import logging
from datetime import timedelta
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import (
    DataUpdateCoordinator,
    UpdateFailed,
)

from .api import TuyaVacuumApi, parse_map_metadata

_LOGGER = logging.getLogger(__name__)

DEFAULT_SCAN_INTERVAL = timedelta(seconds=10)


class TuyaVacuumCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Coordinator that polls device status and maintains map archive."""

    def __init__(
        self,
        hass: HomeAssistant,
        api: TuyaVacuumApi,
        device_id: str,
        track_position: bool = True,
    ) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            name="tuya_vacuum_full",
            update_interval=DEFAULT_SCAN_INTERVAL if track_position else None,
        )
        self.api = api
        self.device_id = device_id
        self.track_position = track_position
        self.maps: list[dict[str, Any]] = []
        self.latest_map_bytes: bytes | None = None
        self.latest_meta: dict[str, Any] | None = None

    async def _async_update_data(self) -> dict[str, Any]:
        """Poll device status for position/heading."""
        if not self.track_position:
            return {"status": [], "position": {"x": None, "y": None, "heading": None}}
        try:
            status = await self.api.get_device_status()
        except Exception as exc:  # pylint: disable=broad-except
            raise UpdateFailed(f"Error polling device status: {exc}") from exc

        position = self._extract_position(status)
        return {
            "status": status,
            "position": position,
        }

    @staticmethod
    def _extract_position(status: list[dict[str, Any]]) -> dict[str, Any]:
        """Extract pose/geometry from the DP list.

        This device (Tuvio TR04MLBB / firmware 2.6.98) does NOT expose
        position_x / position_y DPs. Geometry travels inside the raw
        ``command_trans`` DP as an ``aa``-framed packet of i16 millimetre
        points, so it is decoded with :mod:`pose`.
        """
        from .pose import parse_pose

        result: dict[str, Any] = {
            "x": None,
            "y": None,
            "heading": None,
            "points": [],
            "source": None,
        }
        dps = {d.get("code"): d.get("value") for d in status}

        frame = parse_pose(dps.get("command_trans") or "")
        if frame:
            result.update({
                "x": frame["center"]["x"],
                "y": frame["center"]["y"],
                "points": frame["points"],
                "bbox": frame["bbox"],
                "source": "command_trans",
            })
            return result

        # Fallback for other firmwares that do expose explicit position DPs.
        for code, value in dps.items():
            lower = str(code).lower()
            if lower in ("position_x", "pos_x"):
                result["x"] = value
            elif lower in ("position_y", "pos_y"):
                result["y"] = value
            elif lower in ("heading", "angle", "pos_angle"):
                result["heading"] = value
        return result

    async def async_fetch_map_archive(self) -> list[dict[str, Any]]:
        """Fetch and cache the historic map archive."""
        try:
            logs = await self.api.get_map_list()
        except Exception as exc:  # pylint: disable=broad-except
            _LOGGER.error("Failed to fetch map list: %s", exc)
            return self.maps

        maps: list[dict[str, Any]] = []
        for entry in logs:
            try:
                meta = parse_map_metadata(entry)
                url = entry.get("file_url") or entry.get("url")
                if not url:
                    continue
                raw = await self.api.get_map_image(url)
                decoded = self.api.lz4_decompress_tolerant(raw)
                meta["raw"] = decoded
                maps.append(meta)
            except Exception as exc:  # pylint: disable=broad-except
                _LOGGER.warning("Failed to process map %s: %s", entry, exc)

        maps.sort(key=lambda m: m.get("timestamp") or 0)
        self.maps = maps
        if maps:
            self.latest_meta = maps[-1]
            self.latest_map_bytes = maps[-1]["raw"]
            _LOGGER.info("Loaded %d maps; latest record_id=%s", len(maps),
                         self.latest_meta.get("record_id"))
        return maps

    async def async_latest_map(self) -> bytes | None:
        """Get the latest map, fetching archive if empty."""
        if self.latest_map_bytes is None:
            await self.async_fetch_map_archive()
        return self.latest_map_bytes