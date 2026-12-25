"""Config flow for Samsung AC Local."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult

from .api import SamsungACError, connect_ac, read_pem_file
from .const import (
    CONF_CERT_PATH,
    CONF_HOST,
    CONF_KEY_PATH,
    CONF_PORT,
    DEFAULT_PORT,
    DOMAIN,
)

_LOGGER = logging.getLogger(__name__)

USER_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_HOST): str,
        vol.Optional(CONF_PORT, default=DEFAULT_PORT): vol.All(
            vol.Coerce(int), vol.Range(min=1, max=65535)
        ),
        vol.Required(CONF_CERT_PATH): str,
        vol.Required(CONF_KEY_PATH): str,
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
            errors, device, port = await self._validate_connection(user_input)
            if errors:
                return self.async_show_form(
                    step_id="user", data_schema=USER_SCHEMA, errors=errors
                )
            await self.async_set_unique_id(device.get("di") or user_input[CONF_HOST])
            self._abort_if_unique_id_configured()
            return self.async_create_entry(
                title=device.get("n") or f"Samsung AC ({user_input[CONF_HOST]})",
                data={**user_input, CONF_PORT: port},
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
            errors, _device, port = await self._validate_connection(user_input)
            if errors:
                return self.async_show_form(
                    step_id="reauth_confirm", data_schema=USER_SCHEMA, errors=errors
                )
            self.hass.config_entries.async_update_entry(
                self._get_reauth_entry(),
                data={**user_input, CONF_PORT: port},
            )
            return self.async_abort(reason="reauth_successful")

        return self.async_show_form(step_id="reauth_confirm", data_schema=USER_SCHEMA)

    async def _validate_connection(
        self, user_input: dict[str, Any]
    ) -> tuple[dict[str, str], dict, int]:
        """Try a live DTLS connection to the AC.

        Returns (errors, device, port); errors is empty on success.
        """
        cert_path = self.hass.config.path(user_input[CONF_CERT_PATH])
        key_path = self.hass.config.path(user_input[CONF_KEY_PATH])
        try:
            cert_pem, key_pem = await asyncio.gather(
                self.hass.async_add_executor_job(read_pem_file, cert_path),
                self.hass.async_add_executor_job(read_pem_file, key_path),
            )
            client, port = await connect_ac(
                user_input[CONF_HOST],
                user_input.get(CONF_PORT, DEFAULT_PORT),
                cert_pem,
                key_pem,
            )
        except (OSError, SamsungACError) as err:
            _LOGGER.error("Could not validate the Samsung AC connection: %s", err)
            return (
                {"base": "cannot_connect"},
                {},
                user_input.get(CONF_PORT, DEFAULT_PORT),
            )
        device = client.device
        await client.close()
        return {}, device, port
