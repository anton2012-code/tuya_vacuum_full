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
)

_LOGGER = logging.getLogger(__name__)


class TuyaVacuumConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for the integration."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        """Show the form to the user and process input."""
        if user_input is not None:
            # Try a quick authentication to surface credential errors early.
            from .api import TuyaVacuumApi

            api = TuyaVacuumApi(
                user_input[CONF_CLIENT_ID],
                user_input[CONF_CLIENT_SECRET],
                user_input.get(CONF_REGION, "EU"),
                user_input.get(CONF_DEVICE_ID),
            )
            try:
                await api.async_authenticate()
            except Exception as exc:  # pylint: disable=broad-except
                _LOGGER.error("Config flow authentication failed: %s", exc)
                return self.async_show_form(
                    step_id="user",
                    data_schema=self._step_schema(),
                    errors={"base": "auth"},
                )
            finally:
                await api.close()

            return self.async_create_entry(title="Tuya Vacuum", data=user_input)

        return self.async_show_form(step_id="user", data_schema=self._step_schema())

    def _step_schema(self) -> vol.Schema:
        """Return the schema for the user step."""
        return vol.Schema(
            {
                vol.Required(CONF_CLIENT_ID): str,
                vol.Required(CONF_CLIENT_SECRET): str,
                vol.Required(CONF_REGION, default="EU"): vol.In(["EU", "US", "CN", "IN"]),
                vol.Required(CONF_DEVICE_ID): str,
                vol.Optional(CONF_MAP_SCALE, default=0.05): vol.Coerce(float),
                vol.Optional(CONF_TRACK_POSITION, default=True): bool,
            }
        )
