"""Config flow for Samsung AC Local."""

from collections.abc import Mapping
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult

from .const import DOMAIN

USER_SCHEMA = vol.Schema(
    {
        vol.Required("host"): str,
        vol.Required("cert_path"): str,
        vol.Required("key_path"): str,
    }
)


class SamsungACLocalConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Samsung AC Local."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle the initial user setup."""
        if user_input is not None:
            # In a real implementation, we should verify connectivity here.
            # For now, we just accept the input.
            return self.async_create_entry(
                title=f"Samsung AC ({user_input['host']})",
                data=user_input,
            )

        return self.async_show_form(step_id="user", data_schema=USER_SCHEMA)

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Perform reauth upon migration of old entries."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Confirm reauth."""
        if user_input is not None:
            self.hass.config_entries.async_update_entry(
                self._get_reauth_entry(), data=user_input
            )
            return self.async_abort(reason="reauth_successful")

        return self.async_show_form(
            step_id="reauth_confirm", data_schema=USER_SCHEMA
        )
