"""The samsung_ac_local integration."""

from homeassistant.core import HomeAssistant
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST

from .const import DOMAIN
from .api import SamsungACClient

async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Samsung AC Local from a config entry."""
    host = entry.data["host"]
    cert_path = entry.data["cert_path"]
    key_path = entry.data["key_path"]

    # In a real implementation, we would manage the lifecycle of the client.
    # We might store it in hass.data[DOMAIN][entry.entry_id]
    
    client = SamsungACClient(
        host=host,
        port=49154,  # Default discovered port
        cert_pem=cert_path,
        key_pem=key_path,
    )
    
    hass.data.setdefault(DOMAIN, {})
    hass.data[DOMAIN][entry.entry_id] = client

    # Here we would start the climate entity setup.
    # For now, we just return true.
    return True

async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload Samsung AC Local."""
    client = hass.data[DOMAIN].pop(entry.entry_id)
    await client.close()
    return True
