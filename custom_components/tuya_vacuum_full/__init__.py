"""Tuya Vacuum (Full) integration."""
from __future__ import annotations

import logging
import os
from pathlib import Path

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.components.http import StaticPathConfig

from .const import (
    DOMAIN,
    CONF_CLIENT_ID,
    CONF_CLIENT_SECRET,
    CONF_REGION,
    CONF_DEVICE_ID,
    CONF_MAP_SCALE,
    CONF_TRACK_POSITION,
    CONF_APP_CODE,
)
from .api import TuyaVacuumApi
from .coordinator import TuyaVacuumCoordinator
from .services import async_setup_services, async_unload_services

_LOGGER = logging.getLogger(__name__)

PLATFORMS = ["camera", "binary_sensor", "sensor"]

PANEL_URL = "tuya_vacuum"
PANEL_TITLE = "Tuvio Vacuum"
PANEL_ICON = "mdi:robot-vacuum"
PANEL_DIR = Path(__file__).parent / "panels"
STATIC_PATH = f"/{DOMAIN}_static"


async def _register_static_and_panel(hass: HomeAssistant) -> None:
    """Serve the panel directory and register the sidebar iframe panel.

    Must run after the ``frontend`` component is set up, otherwise
    async_register_built_in_panel fails with "Component frontend is not
    configured". We therefore depend on HA finishing startup.
    """
    from homeassistant.components import frontend

    static_ok = False
    try:
        await hass.http.async_register_static_paths(
            [StaticPathConfig(STATIC_PATH, str(PANEL_DIR), False)]
        )
        static_ok = True
    except Exception as exc:  # noqa: BLE001
        _LOGGER.warning("Static path registration failed: %s", exc)

    if not static_ok:
        return

    try:
        frontend.async_register_built_in_panel(
            hass,
            component_name="iframe",
            sidebar_title=PANEL_TITLE,
            sidebar_icon=PANEL_ICON,
            frontend_url_path=PANEL_URL,
            config={"url": f"{STATIC_PATH}/index.html"},
            require_admin=False,
        )
        _LOGGER.info("Panel '%s' registered at /%s", PANEL_TITLE, PANEL_URL)
    except Exception as exc:  # noqa: BLE001
        _LOGGER.error("Panel registration failed: %s", exc)


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Prepare the integration."""
    hass.data.setdefault(DOMAIN, {})
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Tuya Vacuum (Full) from a config entry."""
    api = TuyaVacuumApi(
        entry.data[CONF_CLIENT_ID],
        entry.data[CONF_CLIENT_SECRET],
        entry.data.get(CONF_REGION, "eu"),
        entry.data.get(CONF_DEVICE_ID),
        app_code=entry.data.get(CONF_APP_CODE, ""),
    )
    await api.async_authenticate()

    coordinator = TuyaVacuumCoordinator(
        hass, api, entry.data.get(CONF_DEVICE_ID), entry.data.get(CONF_TRACK_POSITION, True)
    )
    await coordinator.async_config_entry_first_refresh()

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = {
        "api": api,
        "coordinator": coordinator,
    }

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    await async_setup_services(hass, entry)

    # Panels require the frontend to be ready; register once HA has started.
    async def _deferred_panel(_event=None) -> None:
        if hass.data.setdefault(DOMAIN, {}).get("_panel_registered"):
            return
        hass.data[DOMAIN]["_panel_registered"] = True
        await _register_static_and_panel(hass)

    from homeassistant.const import EVENT_HOMEASSISTANT_STARTED

    if hass.is_running:
        await _deferred_panel()
    else:
        hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STARTED, _deferred_panel)

    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        await async_unload_services(hass, entry)
        runtime = hass.data[DOMAIN].pop(entry.entry_id, None)
        if runtime and runtime.get("api"):
            await runtime["api"].close()
    return unload_ok
