"""Config flow for Samsung AC Local."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.helpers import selector

from .api import SamsungACError, connect_ac
from .certs import resolve_credentials
from .const import (
    CONF_CERT_PATH,
    CONF_HOST,
    CONF_KEY_PATH,
    CONF_PORT,
    DEFAULT_PORT,
    DOMAIN,
)
from .discovery import DiscoveredAC, discover_air_conditioners

_LOGGER = logging.getLogger(__name__)

USER_SCHEMA = vol.Schema(
    {
        vol.Optional(CONF_HOST): str,
        vol.Optional(CONF_PORT, default=DEFAULT_PORT): vol.All(
            vol.Coerce(int), vol.Range(min=1, max=65535)
        ),
        vol.Optional(CONF_CERT_PATH): str,
        vol.Optional(CONF_KEY_PATH): str,
    }
)


class SamsungACLocalConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Samsung AC Local."""

    VERSION = 1

    _discovered: list[DiscoveredAC] | None = None
    _discovery_input: dict[str, Any] | None = None
    _discovery_reauth: bool = False

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle the initial user setup."""
        return await self._process_input(user_input, reauth=False)

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Perform reauth upon migration of old entries."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Confirm reauth."""
        return await self._process_input(user_input, reauth=True)

    async def async_step_pick_device(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Let the user choose between several discovered air conditioners."""
        if self._discovered is None:
            # State was lost (for instance across a Home Assistant restart);
            # there is nothing to pick from, so start over.
            return await self.async_step_user()
        if user_input is None:
            return self.async_show_form(
                step_id="pick_device",
                data_schema=self._pick_schema(),
                description_placeholders={"count": str(len(self._discovered))},
            )
        device = next(
            (found for found in self._discovered if found.host == user_input[CONF_HOST]),
            None,
        )
        if device is None:
            # The selection no longer matches the discovery results.
            return await self.async_step_user()
        data = dict(self._discovery_input or {})
        data[CONF_HOST] = device.host
        if device.port is not None:
            data[CONF_PORT] = device.port
        reauth = self._discovery_reauth
        self._discovered = None
        self._discovery_input = None
        self._discovery_reauth = False
        return await self._validate_and_finish(data, reauth=reauth)

    async def _process_input(
        self, user_input: dict[str, Any] | None, *, reauth: bool
    ) -> ConfigFlowResult:
        """Shared handler for the user and reauth_confirm steps."""
        step_id = "reauth_confirm" if reauth else "user"
        if user_input is None:
            return self.async_show_form(step_id=step_id, data_schema=USER_SCHEMA)

        data: dict[str, Any] = dict(user_input)
        for key in (CONF_HOST, CONF_CERT_PATH, CONF_KEY_PATH):
            if isinstance(data.get(key), str):
                data[key] = data[key].strip()

        errors: dict[str, str] = {}
        if bool(data.get(CONF_CERT_PATH)) != bool(data.get(CONF_KEY_PATH)):
            errors = {
                CONF_CERT_PATH: "cert_key_mismatch",
                CONF_KEY_PATH: "cert_key_mismatch",
            }
        elif not data.get(CONF_HOST):
            devices = await self.hass.async_add_executor_job(discover_air_conditioners)
            if not devices:
                errors = {"base": "no_devices_found"}
            elif len(devices) == 1:
                data[CONF_HOST] = devices[0].host
                if devices[0].port is not None:
                    data[CONF_PORT] = devices[0].port
            else:
                self._discovered = devices
                self._discovery_input = data
                self._discovery_reauth = reauth
                return self.async_show_form(
                    step_id="pick_device",
                    data_schema=self._pick_schema(),
                    description_placeholders={"count": str(len(devices))},
                )

        if errors:
            return self.async_show_form(
                step_id=step_id, data_schema=USER_SCHEMA, errors=errors
            )
        return await self._validate_and_finish(data, reauth=reauth)

    def _pick_schema(self) -> vol.Schema:
        """Form schema for choosing between discovered air conditioners."""
        options = [
            selector.SelectOptionDict(
                value=device.host,
                label=(
                    f"{device.name} ({device.host})"
                    if device.name
                    else f"Samsung AC ({device.host})"
                ),
            )
            for device in self._discovered or []
        ]
        return vol.Schema(
            {vol.Required(CONF_HOST): selector.SelectSelector(
                selector.SelectSelectorConfig(options=options)
            )}
        )

    async def _validate_and_finish(
        self, data: dict[str, Any], *, reauth: bool
    ) -> ConfigFlowResult:
        """Verify the connection live, then save or update the entry."""
        step_id = "reauth_confirm" if reauth else "user"
        errors, device, port = await self._validate_connection(data)
        if errors:
            return self.async_show_form(
                step_id=step_id, data_schema=USER_SCHEMA, errors=errors
            )
        entry_data: dict[str, Any] = {
            CONF_HOST: data[CONF_HOST],
            CONF_PORT: port,
        }
        if data.get(CONF_CERT_PATH) and data.get(CONF_KEY_PATH):
            entry_data[CONF_CERT_PATH] = data[CONF_CERT_PATH]
            entry_data[CONF_KEY_PATH] = data[CONF_KEY_PATH]
        if reauth:
            self.hass.config_entries.async_update_entry(
                self._get_reauth_entry(), data=entry_data
            )
            return self.async_abort(reason="reauth_successful")
        await self.async_set_unique_id(device.get("di") or data[CONF_HOST])
        self._abort_if_unique_id_configured()
        return self.async_create_entry(
            title=device.get("n") or f"Samsung AC ({data[CONF_HOST]})",
            data=entry_data,
        )

    async def _validate_connection(
        self, data: dict[str, Any]
    ) -> tuple[dict[str, str], dict, int]:
        """Try a live DTLS connection to the AC.

        Returns (errors, device, port); errors is empty on success.
        """
        host = data[CONF_HOST]
        port = data.get(CONF_PORT) or DEFAULT_PORT
        cert_rel = data.get(CONF_CERT_PATH)
        key_rel = data.get(CONF_KEY_PATH)
        try:
            cert_pem, key_pem = await self.hass.async_add_executor_job(
                resolve_credentials,
                self.hass.config.path(cert_rel) if cert_rel else None,
                self.hass.config.path(key_rel) if key_rel else None,
            )
            client, worked_port = await connect_ac(host, port, cert_pem, key_pem)
        except (OSError, SamsungACError) as err:
            _LOGGER.error("Could not validate the Samsung AC connection: %s", err)
            return {"base": "cannot_connect"}, {}, port
        device = client.device
        await client.close()
        return {}, device, worked_port
