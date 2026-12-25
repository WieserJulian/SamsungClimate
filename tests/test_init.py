"""Tests for the Samsung AC Local integration setup."""
from unittest.mock import AsyncMock, MagicMock

from custom_components.samsung_ac_local import PLATFORMS, async_setup_entry, async_unload_entry
from custom_components.samsung_ac_local.const import DOMAIN


def _make_entry() -> MagicMock:
    """Create a mocked config entry."""
    entry = MagicMock()
    entry.entry_id = "test-entry"
    entry.title = "Test AC"
    entry.data = {
        "host": "192.168.1.125",
        "cert_path": "/config/certs/client_fullchain.pem",
        "key_path": "/config/certs/client.key",
    }
    return entry


async def test_async_setup_entry():
    """Test that setup stores the client and forwards platforms."""
    hass = MagicMock()
    hass.data = {}
    hass.config_entries.async_forward_entry_setups = AsyncMock()
    entry = _make_entry()

    assert await async_setup_entry(hass, entry) is True
    assert "test-entry" in hass.data[DOMAIN]
    hass.config_entries.async_forward_entry_setups.assert_awaited_once_with(entry, PLATFORMS)


async def test_async_unload_entry():
    """Test that unloading removes the client and closes it."""
    hass = MagicMock()
    client = MagicMock()
    client.close = AsyncMock()
    hass.data = {DOMAIN: {"test-entry": client}}
    hass.config_entries.async_unload_platforms = AsyncMock(return_value=True)
    entry = _make_entry()

    assert await async_unload_entry(hass, entry) is True
    client.close.assert_awaited_once()
    assert "test-entry" not in hass.data[DOMAIN]


async def test_async_unload_entry_platform_failure():
    """Test that a failed platform unload keeps the client."""
    hass = MagicMock()
    client = MagicMock()
    client.close = AsyncMock()
    hass.data = {DOMAIN: {"test-entry": client}}
    hass.config_entries.async_unload_platforms = AsyncMock(return_value=False)
    entry = _make_entry()

    assert await async_unload_entry(hass, entry) is False
    client.close.assert_not_awaited()
    assert "test-entry" in hass.data[DOMAIN]
