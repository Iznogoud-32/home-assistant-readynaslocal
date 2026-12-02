"""Config flow for the ReadyNAS integration."""

import voluptuous as vol
from homeassistant import config_entries

from . import create_api
from .const import DOMAIN
from .pyreadynas import ReadyNASAuthError, ReadyNASError

SCHEMA = vol.Schema(
    {
        vol.Required("host"): str,
        vol.Required("username"): str,
        vol.Required("password"): str,
        vol.Optional("use_ssl", default=True): bool,
        vol.Optional("verify_ssl", default=False): bool,
    }
)


class ReadyNASConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle the setup form."""

    VERSION = 1

    async def async_step_user(self, user_input=None):
        errors = {}
        if user_input is not None:
            await self.async_set_unique_id(f"readynas_{user_input['host']}")
            self._abort_if_unique_id_configured()
            try:
                await create_api(self.hass, user_input).get_health()
            except ReadyNASAuthError:
                errors["base"] = "invalid_auth"
            except ReadyNASError:
                errors["base"] = "cannot_connect"
            else:
                return self.async_create_entry(
                    title=f"ReadyNAS ({user_input['host']})", data=user_input
                )
        return self.async_show_form(step_id="user", data_schema=SCHEMA, errors=errors)
