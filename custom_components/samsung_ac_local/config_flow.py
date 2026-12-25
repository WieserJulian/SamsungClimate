"""Config flow for Samsung AC Local."""

from homeassistant import config_entries
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers import config_validation as vol

from .const import DOMAIN

CONFIG_FLOW_DATA = {
    "host": str,
    "cert_path": str,
    "key_path": str,
}

class SamsungACLocalConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Samsung AC Local."""

    CAN_HANDLE_RECONFIG = True

    async def async_step_user(self, user_input=None):
        """Handle the initial user setup."""
        errors = {}

        if user_input is not None:
            # In a real implementation, we should verify connectivity here.
            # For now, we just accept the input.
            return self.async_create_entry(title=f"Samsung AC ({user_input['host']})", data=user_input)

        data = vol.Schema({
            vol.Required("host"): str,
            vol.Required("cert_path"): str,
            vol.Required("key_path"): str,
        }).schema

        return self.async_show_form(
            step_id="user", data=data, errors=errors
        )

    async def async_step_reauth(self, entry):
        """Handle re-authentication."""
        return self.async_show_form(step_id="reauth")
