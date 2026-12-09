"""Config flow for Tuya Vacuum (Full)."""
from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResult

from .const import (
    DOMAIN,
    CONF_CLIENT_ID,
    CONF_CLIENT_SECRET,
    CONF_REGION,
    CONF_DEVICE_ID,
    CONF_MAP_SCALE,
    CONF_TRACK_POSITION,
    CONF_APP_CODE,
    REGIONS,
)

_LOGGER = logging.getLogger(__name__)


def _schema(defaults: dict[str, Any] | None = None) -> vol.Schema:
    d = defaults or {}
    return vol.Schema(
        {
            vol.Required(CONF_CLIENT_ID, default=d.get(CONF_CLIENT_ID, "")): str,
            vol.Required(CONF_CLIENT_SECRET, default=d.get(CONF_CLIENT_SECRET, "")): str,
            vol.Required(CONF_REGION, default=d.get(CONF_REGION, "eu")): vol.In(REGIONS),
            vol.Required(CONF_DEVICE_ID, default=d.get(CONF_DEVICE_ID, "")): str,
            vol.Optional(CONF_APP_CODE, default=d.get(CONF_APP_CODE, "")): str,
            vol.Optional(CONF_MAP_SCALE, default=d.get(CONF_MAP_SCALE, 5)): vol.Coerce(int),
            vol.Optional(CONF_TRACK_POSITION, default=d.get(CONF_TRACK_POSITION, True)): bool,
        }
    )


class TuyaVacuumConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for the integration."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        """Show the form to the user and process input."""
        errors: dict[str, str] = {}
        if user_input is not None:
            from .api import TuyaVacuumApi

            api = TuyaVacuumApi(
                user_input[CONF_CLIENT_ID],
                user_input[CONF_CLIENT_SECRET],
                user_input.get(CONF_REGION, "eu"),
                user_input.get(CONF_DEVICE_ID),
                app_code=user_input.get(CONF_APP_CODE, ""),
            )
            try:
                await api.async_authenticate()
            except Exception as exc:  # pylint: disable=broad-except
                _LOGGER.error("Config flow authentication failed: %s", exc)
                errors["base"] = "invalid_auth"
            finally:
                await api.close()

            if not errors:
                await self.async_set_unique_id(user_input[CONF_DEVICE_ID])
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=f"Tuya Vacuum ({user_input[CONF_DEVICE_ID][-6:]})",
                    data=user_input,
                )

        return self.async_show_form(
            step_id="user", data_schema=_schema(user_input), errors=errors
        )
