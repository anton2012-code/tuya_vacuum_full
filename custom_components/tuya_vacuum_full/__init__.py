"""Tuya Vacuum (Full) integration."""
from __future__ import annotations

import logging
import os
from pathlib import Path

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.components.frontend import async_register_built_in_panel

from .const import DOMAIN, CONF_CLIENT_ID, CONF_CLIENT_SECRET, CONF_REGION, CONF_DEVICE_ID, CONF_MAP_SCALE, CONF_TRACK_POSITION
from .api import TuyaVacuumApi
from .coordinator import TuyaVacuumCoordinator
from .services import async_setup_services, async_unload_services

_LOGGER = logging.getLogger(__name__)

PLATFORMS = ["camera", "binary_sensor", "position_sensor"]

PANEL_URL = "tuya_vacuum"
PANEL_TITLE = "Tuvio Vacuum"
PANEL_ICON = "mdi:robot-vacuum"

async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    return True

async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Tuya Vacuum (Full) from a config entry."""
    # -----------------------------------------------------------------
    # Create API instance
    # -----------------------------------------------------------------
    api = TuyaVacuumApi(entry.data["client_id"], entry.data["client_secret"], entry.data["region"], entry.data["device_id"])
    await api.async_authenticate()

    # -----------------------------------------------------------------
    # Data coordinator (polls map list & position)
    # -----------------------------------------------------------------
    coordinator = TuyaVacuumCoordinator(hass, api, entry.data.get("track_position", True))
    await coordinator.async_config_entry_first_refresh()

    # -----------------------------------------------------------------
    # Store runtime data
    # -----------------------------------------------------------------
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = {
        "api": api,
        "coordinator": coordinator,
    }

    # -----------------------------------------------------------------
    # Register platforms
    # -----------------------------------------------------------------
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    # -----------------------------------------------------------------
    # Register services
    # -----------------------------------------------------------------
    from .services import async_setup_services
    await async_setup_services(hass, entry)

    # -----------------------------------------------------------------
    # Register custom panel
    # -----------------------------------------------------------------
    panel_dir = os.path.join(os.path.dirname(__file__), "panels")
    hass.http.register_static_path(
        f"/api/{DOMAIN}/panel",
        str(Path(__file__).parent / "panels")
    )
    
    async def register_panel():
        """Register the custom panel."""
        try:
            await hass.components.frontend.async_register_built_in_panel(
                "iframe",
                "Tuvio Vacuum",
                "mdi:robot-vacuum",
                f"/api/tuya_vacuum_full/panel/index.html",
                require_admin=False
            )
        except Exception as e:
            _LOGGER.warning("Failed to register panel: %s", e)

    hass.async_create_task(register_panel())

    return True

async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    await async_unload_services(hass, entry)

    # Unload platforms
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)

    if unload_ok:
        runtime = hass.data[DOMAIN].pop(entry.entry_id)
        await runtime["api"].close()
        await async_unload_services(hass, entry)

    return unload_ok