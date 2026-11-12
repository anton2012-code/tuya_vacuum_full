"""Config flow for Tuya Vacuum (Full)."""
from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.core import callback

from .api import TuyaVacuumApi

_LOGGER = logging.getLogger(__name__)

DOMAIN = "tuya_vacuum_full"

# Поля для UI конфигурации
DATA_SCHEMA = vol.Schema(
    {
        vol.Required("client_id"): str,
        vol.Required("client_secret"): str,
        vol.Optional("region", default="EU"): str,
        vol.Required("device_id"): str,
        vol.Optional("map_scale", default=1.0): float,
        vol.Optional("track_position", default=True): bool,
    }
)


class ConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Tuya Vacuum (Full)."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> "OptionsFlowHandler":
        """Get the options flow for this handler."""
        return OptionsFlowHandler(config_entry)

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """Handle the initial step."""
        errors: dict[str, str] = {}

        if user_input is not None:
            try:
                # Инициализируем API и пытаемся получить токен/информацию об устройстве
                api = TuyaVacuumApi(
                    client_id=user_input["client_id"],
                    client_secret=user_input["client_secret"],
                    region=user_input["region"],
                    device_id=user_input["device_id"],
                )
                await api.async_authenticate()

                # Создаем запись конфигурации
                return self.async_create_entry(
                    title="Tuya Vacuum (Full)", data=user_input
                )

            except Exception as exc:  # pylint: disable=broad-except
                _LOGGER.exception("Unexpected exception: %s", exc)
                errors["base"] = "cannot_connect"

        return self.async_show_form(
            step_id="user", data_schema=DATA_SCHEMA, errors=errors
        )


class OptionsFlowHandler(config_entries.OptionsFlow):
    """Handle options flow for Tuya Vacuum (Full)."""

    # Используем встроенное self.config_entry (не присваиваем вручную!)

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """Manage the options."""
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)

        return self.async_show_form(
            step_id="init", data_schema=self.config_entry.options and
            vol.Schema({
                vol.Optional(
                    "map_scale",
                    default=self.config_entry.options.get("map_scale", 1.0),
                ): float,
                vol.Optional(
                    "track_position",
                    default=self.config_entry.options.get("track_position", True),
                ): bool,
            })
        )
