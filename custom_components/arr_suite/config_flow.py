from __future__ import annotations

from typing import Any, Dict

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResult

from .const import (
    DOMAIN,
    CONF_SONARR_URL,
    CONF_SONARR_APIKEY,
    CONF_RADARR_URL,
    CONF_RADARR_APIKEY,
    CONF_JELLYSEERR_URL,
    CONF_JELLYSEERR_APIKEY,
    CONF_SAB_URL,
    CONF_SAB_APIKEY,
)


async def validate_input(hass: HomeAssistant, data: Dict[str, Any]) -> Dict[str, Any]:
    # For now we just accept it – you can later add actual connectivity tests.
    return {"title": "ARR Suite"}


class ArrSuiteConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input: Dict[str, Any] | None = None) -> FlowResult:
        errors: Dict[str, str] = {}

        if user_input is not None:
            info = await validate_input(self.hass, user_input)
            await self.async_set_unique_id(DOMAIN)
            self._abort_if_unique_id_configured()

            return self.async_create_entry(
                title=info["title"],
                data=user_input,
            )

        data_schema = vol.Schema(
            {
                vol.Optional(CONF_SONARR_URL, default="http://host.docker.internal:8989"): str,
                vol.Optional(CONF_SONARR_APIKEY): str,
                vol.Optional(CONF_RADARR_URL, default="http://host.docker.internal:7878"): str,
                vol.Optional(CONF_RADARR_APIKEY): str,
                vol.Optional(CONF_JELLYSEERR_URL, default="http://host.docker.internal:5055"): str,
                vol.Optional(CONF_JELLYSEERR_APIKEY): str,
                vol.Optional(CONF_SAB_URL, default="http://host.docker.internal:8080"): str,
                vol.Optional(CONF_SAB_APIKEY): str,
            }
        )

        return self.async_show_form(
            step_id="user",
            data_schema=data_schema,
            errors=errors,
        )
