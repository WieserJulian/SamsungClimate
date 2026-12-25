"""The samsung_ac_local integration."""

from __future__ import annotations

import asyncio
import logging

from homeassistant.config_entries import ConfigEntry, ConfigEntryNotReady
from homeassistant.core import HomeAssistant

from .api import SamsungACClient, SamsungACError, connect_ac, read_pem_file
from .const import (
    CONF_CERT_PATH,
    CONF_HOST,
    CONF_KEY_PATH,
    CONF_PORT,
    DEFAULT_PORT,
    DOMAIN,
)

_LOGGER = logging.getLogger(__name__)

PLATFORMS = ["climate"]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Samsung AC Local from a config entry."""
    cert_path = hass.config.path(entry.data[CONF_CERT_PATH])
    key_path = hass.config.path(entry.data[CONF_KEY_PATH])
    try:
        cert_pem, key_pem = await asyncio.gather(
            hass.async_add_executor_job(read_pem_file, cert_path),
            hass.async_add_executor_job(read_pem_file, key_path),
        )
        client, _port = await connect_ac(
            entry.data[CONF_HOST],
            entry.data.get(CONF_PORT, DEFAULT_PORT),
            cert_pem,
            key_pem,
        )
    except (OSError, SamsungACError) as err:
        raise ConfigEntryNotReady(
            f"Could not connect to the Samsung AC at {entry.data[CONF_HOST]}: {err}"
        ) from err

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = client
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        client: SamsungACClient = hass.data[DOMAIN].pop(entry.entry_id)
        await client.close()
    return unload_ok
