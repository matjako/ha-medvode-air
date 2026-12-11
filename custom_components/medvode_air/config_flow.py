from __future__ import annotations

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.core import callback

from .const import (
    CONF_DATE_RANGE_HOURS,
    CONF_HISTORY_DAYS,
    CONF_SCAN_INTERVAL,
    DEFAULT_HISTORY_DAYS,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    MAX_HISTORY_DAYS,
    MIN_HISTORY_DAYS,
    MIN_SCAN_INTERVAL,
)


def _schema(scan_interval: int, history_days: int) -> vol.Schema:
    return vol.Schema(
        {
            vol.Optional(CONF_SCAN_INTERVAL, default=scan_interval): vol.All(
                vol.Coerce(int), vol.Range(min=MIN_SCAN_INTERVAL)
            ),
            vol.Optional(CONF_HISTORY_DAYS, default=history_days): vol.All(
                vol.Coerce(int), vol.Range(min=MIN_HISTORY_DAYS, max=MAX_HISTORY_DAYS)
            ),
        }
    )


class MedvodeConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle the config flow for Medvode Air."""

    VERSION = 3

    async def async_step_user(self, user_input=None):
        if self._async_current_entries():
            return self.async_abort(reason="single_instance_allowed")

        if user_input is not None:
            data = self._normalize(user_input)
            if data:
                return self.async_create_entry(title="Medvode Air Quality", data=data)

        return self.async_show_form(
            step_id="user", data_schema=_schema(DEFAULT_SCAN_INTERVAL, DEFAULT_HISTORY_DAYS)
        )

    async def async_step_import(self, import_data):
        if self._async_current_entries():
            return self.async_abort(reason="single_instance_allowed")

        data = self._normalize(import_data or {}) or {
            CONF_SCAN_INTERVAL: DEFAULT_SCAN_INTERVAL,
            CONF_HISTORY_DAYS: DEFAULT_HISTORY_DAYS,
        }
        return self.async_create_entry(title="Medvode Air Quality", data=data)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return MedvodeOptionsFlowHandler()

    @staticmethod
    def _normalize(user_input):
        from . import history_days_from_hours

        try:
            if CONF_HISTORY_DAYS in user_input:
                history_days = int(user_input[CONF_HISTORY_DAYS])
            elif CONF_DATE_RANGE_HOURS in user_input:  # legacy YAML key
                history_days = history_days_from_hours(user_input[CONF_DATE_RANGE_HOURS])
            else:
                history_days = DEFAULT_HISTORY_DAYS
            return {
                CONF_SCAN_INTERVAL: max(
                    MIN_SCAN_INTERVAL,
                    int(user_input.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)),
                ),
                CONF_HISTORY_DAYS: min(MAX_HISTORY_DAYS, max(MIN_HISTORY_DAYS, history_days)),
            }
        except (TypeError, ValueError):
            return None


class MedvodeOptionsFlowHandler(config_entries.OptionsFlow):
    """Handle Medvode Air options.

    Home Assistant provides ``self.config_entry``; assigning it here is
    deprecated and stops working in 2025.12.
    """

    async def async_step_init(self, user_input=None):
        return await self.async_step_user(user_input)

    async def async_step_user(self, user_input=None):
        if user_input is not None:
            data = MedvodeConfigFlow._normalize(user_input)
            if data:
                return self.async_create_entry(title="", data=data)

        current = {
            CONF_SCAN_INTERVAL: DEFAULT_SCAN_INTERVAL,
            CONF_HISTORY_DAYS: DEFAULT_HISTORY_DAYS,
            **self.config_entry.data,
            **self.config_entry.options,
        }

        return self.async_show_form(
            step_id="user",
            data_schema=_schema(current[CONF_SCAN_INTERVAL], current[CONF_HISTORY_DAYS]),
        )
