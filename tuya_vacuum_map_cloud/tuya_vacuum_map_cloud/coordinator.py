"""Coordinator that keeps the latest cloud map for a Tuya vacuum."""

from __future__ import annotations

import logging
from datetime import timedelta

import aiohttp
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import TuyaCloudApi, TuyaError, VacuumMap
from .const import (
    CONF_CLIENT_ID, CONF_CLIENT_SECRET, CONF_DEVICE_ID, CONF_MAP_SCALE,
    CONF_REGION, DEFAULT_MAP_SCALE, DEFAULT_SCAN_INTERVAL, DOMAIN, REGIONS,
)

_LOGGER = logging.getLogger(__name__)


class TuyaMapCoordinator(DataUpdateCoordinator[VacuumMap]):
    """Poll Tuya cloud for the newest map record."""

    def __init__(self, hass: HomeAssistant, entry) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN} {entry.data[CONF_DEVICE_ID]}",
            update_interval=timedelta(seconds=DEFAULT_SCAN_INTERVAL),
        )
        self._device_id = entry.data[CONF_DEVICE_ID]
        region = entry.data.get(CONF_REGION, "eu")
        host = REGIONS.get(region, REGIONS["eu"])
        self._api = TuyaCloudApi(
            f"https://{host}",
            entry.data[CONF_CLIENT_ID],
            entry.data[CONF_CLIENT_SECRET],
            async_get_clientsession(hass),
        )
        self._scale = int(entry.options.get(
            CONF_MAP_SCALE, entry.data.get(CONF_MAP_SCALE, DEFAULT_MAP_SCALE)))

    async def _async_update_data(self) -> VacuumMap:
        try:
            return await self._api.fetch_map(self._device_id, scale=self._scale)
        except TuyaError as err:
            raise UpdateFailed(str(err)) from err
        except (KeyError, TypeError, ValueError) as err:
            raise UpdateFailed(f"Некорректный ответ Tuya: {err}") from err
        except (aiohttp.ClientError, TimeoutError) as err:
            raise UpdateFailed(f"Нет связи с облаком Tuya: {err}") from err