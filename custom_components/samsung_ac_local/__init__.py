"""The samsung_ac_local integration."""

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .api import SamsungACClient
from .const import DOMAIN

PLATFORMS = ["climate"]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Samsung AC Local from a config entry."""
    client = SamsungACClient(
        host=entry.data["host"],
        port=49154,  # Default discovered port
        cert_pem=entry.data["cert_path"],
        key_pem=entry.data["key_path"],
    )
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = client

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload Samsung AC Local."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        client = hass.data[DOMAIN].pop(entry.entry_id)
        await client.close()
    return unload_ok
