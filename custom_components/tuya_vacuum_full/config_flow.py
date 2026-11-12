"""Config flow for Tuya Vacuum (Full)."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResult
from homeassistant.helpers import selector

from .api import TuyaAuthError, TuyaCloudAPI, TuyaError
from .const import (
    CONF_CLIENT_ID,
    CONF_CLIENT_SECRET,
    CONF_DEVICE_ID,
    CONF_MAP_SCALE,
    CONF_REGION,
    CONF_TRACK_POSITION,
    DEFAULT_MAP_SCALE,
    DEFAULT_REGION,
    DOMAIN,
    REGIONS,
)

_LOGGER = logging.getLogger(__name__)


def _schema(defaults: dict[str, Any] | None = None) -> vol.Schema:
    defaults = defaults or {}
    return vol.Schema({
        vol.Required(CONF_CLIENT_ID,
                     default=defaults.get(CONF_CLIENT_ID, "")): str,
        vol.Required(CONF_CLIENT_SECRET,
                     default=defaults.get(CONF_CLIENT_SECRET, "")): str,
        vol.Required(CONF_REGION,
                     default=defaults.get(CONF_REGION, DEFAULT_REGION)):
            selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=list(REGIONS.keys()),
                    translation_key="region",
                    mode=selector.SelectSelectorMode.DROPDOWN)),
        vol.Required(CONF_DEVICE_ID,
                     default=defaults.get(CONF_DEVICE_ID, "")): str,
        vol.Optional(CONF_MAP_SCALE,
                     default=defaults.get(CONF_MAP_SCALE, DEFAULT_MAP_SCALE)):
            vol.All(vol.Coerce(int), vol.Range(min=1, max=20)),
        vol.Optional(CONF_TRACK_POSITION,
                     default=defaults.get(CONF_TRACK_POSITION, True)): bool,
    })


async def _validate(hass: HomeAssistant, data: dict[str, Any]) -> dict[str, str]:
    """Validate credentials by fetching a token. Returns error dict."""
    import aiohttp
    host = REGIONS[data[CONF_REGION]]
    async with aiohttp.ClientSession() as session:
        api = TuyaCloudAPI(f"https://{host}", data[CONF_CLIENT_ID],
                           data[CONF_CLIENT_SECRET], session)
        try:
            await api.get_token()
        except TuyaAuthError:
            return {"base": "invalid_auth"}
        except TuyaError as err:
            return {"base": "cannot_connect", "error": str(err)}
    return {}


class TuyaVacuumFullConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Tuya Vacuum (Full)."""

    VERSION = 1

    async def async_step_user(
            self, user_input: dict[str, Any] | None = None) -> FlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            await self.async_set_unique_id(user_input[CONF_DEVICE_ID])
            self._abort_if_unique_id_configured()
            errors = await _validate(self.hass, user_input)
            if not errors:
                title = f"Tuya Vacuum {user_input[CONF_DEVICE_ID][-6:]}"
                # NOTE: use self.config_entry correctly - never assign to it.
                return self.async_create_entry(title=title, data=user_input)
        return self.async_show_form(
            step_id="user", data_schema=_schema(user_input), errors=errors)

    async def async_step_reauth(
            self, entry_data: dict[str, Any]) -> FlowResult:
        """Re-authenticate when the token expires permanently."""
        self._reauth_entry = self.hass.config_entries.async_get_entry(
            self.context["entry_id"])
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
            self, user_input: dict[str, Any] | None = None) -> FlowResult:
        errors: dict[str, str] = {}
        entry = self._reauth_entry
        if user_input is not None:
            errors = await _validate(self.hass, {**entry.data, **user_input})
            if not errors:
                self.hass.config_entries.async_update_entry(
                    entry, data={**entry.data, **user_input})
                await self.hass.config_entries.async_reload(entry.entry_id)
                return self.async_abort(reason="reauth_successful")
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({
                vol.Required(CONF_CLIENT_ID,
                             default=entry.data.get(CONF_CLIENT_ID, "")): str,
                vol.Required(CONF_CLIENT_SECRET,
                             default=entry.data.get(CONF_CLIENT_SECRET, "")): str,
            }),
            errors=errors,
        )

    @staticmethod
    def async_get_options_flow(config_entry):
        return TuyaVacuumFullOptionsFlow(config_entry)


class TuyaVacuumFullOptionsFlow(config_entries.OptionsFlow):
    """Options flow: map scale + scan interval + position tracking."""

    def __init__(self, config_entry) -> None:
        # Do NOT assign self.config_entry (read-only property since 2024.11).
        self._entry = config_entry

    async def async_step_init(
            self, user_input: dict[str, Any] | None = None) -> FlowResult:
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema({
                vol.Optional(CONF_MAP_SCALE,
                             default=self._entry.options.get(
                                 CONF_MAP_SCALE, DEFAULT_MAP_SCALE)):
                    vol.All(vol.Coerce(int), vol.Range(min=1, max=20)),
                vol.Optional(CONF_TRACK_POSITION,
                             default=self._entry.options.get(
                                 CONF_TRACK_POSITION, True)): bool,
                vol.Optional("scan_interval",
                             default=self._entry.options.get(
                                 "scan_interval", 60)):
                    vol.All(vol.Coerce(int), vol.Range(min=30, max=86400)),
            }),
        )