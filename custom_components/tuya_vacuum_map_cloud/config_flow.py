"""Config flow for Tuya Vacuum Map (Cloud)."""
from __future__ import annotations

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.const import CONF_NAME
from homeassistant.core import callback

from .const import (
    CONF_CLIENT_ID, CONF_CLIENT_SECRET, CONF_DEVICE_ID, CONF_MAP_SCALE,
    CONF_REGION, DEFAULT_MAP_SCALE, DEFAULT_REGION, DOMAIN, REGIONS,
)


class TuyaVacuumMapConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Set up a cloud map camera."""

    VERSION = 1

    async def async_step_user(self, user_input=None):
        errors = {}
        if user_input is not None:
            await self.async_set_unique_id(user_input[CONF_DEVICE_ID].strip())
            self._abort_if_unique_id_configured()
            return self.async_create_entry(
                title=user_input.get(CONF_NAME) or "Tuya Vacuum Map",
                data={**user_input, CONF_DEVICE_ID: user_input[CONF_DEVICE_ID].strip()},
            )

        schema = vol.Schema({
            vol.Required(CONF_CLIENT_ID): str,
            vol.Required(CONF_CLIENT_SECRET): str,
            vol.Required(CONF_REGION, default=DEFAULT_REGION): vol.In(REGIONS),
            vol.Required(CONF_DEVICE_ID): str,
            vol.Optional(CONF_NAME, default="Tuya Vacuum Map"): str,
            vol.Optional(CONF_MAP_SCALE, default=DEFAULT_MAP_SCALE): vol.All(
                int, vol.Range(min=1, max=10)),
        })
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return TuyaVacuumMapOptionsFlow(config_entry)


class TuyaVacuumMapOptionsFlow(config_entries.OptionsFlow):
    """Manage camera scale option."""

    def __init__(self, config_entry):
        self.config_entry = config_entry

    async def async_step_init(self, user_input=None):
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)
        schema = vol.Schema({vol.Optional(
            CONF_MAP_SCALE, default=self.config_entry.options.get(
                CONF_MAP_SCALE, self.config_entry.data.get(CONF_MAP_SCALE, DEFAULT_MAP_SCALE)
            )): vol.All(int, vol.Range(min=1, max=10))})
        return self.async_show_form(step_id="init", data_schema=schema)
