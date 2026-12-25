"""Tests for the Samsung AC Local integration setup."""

from unittest.mock import AsyncMock, MagicMock

import pytest

from homeassistant.config_entries import ConfigEntryNotReady

import custom_components.samsung_ac_local as integration
from custom_components.samsung_ac_local import (
    PLATFORMS,
    async_setup_entry,
    async_unload_entry,
)
from custom_components.samsung_ac_local.api import SamsungACConnectionError
from custom_components.samsung_ac_local.const import DOMAIN


def _make_entry() -> MagicMock:
    """Create a mocked config entry."""
    entry = MagicMock()
    entry.entry_id = "test-entry"
    entry.title = "Test AC"
    entry.data = {
        "host": "192.168.1.125",
        "port": 49154,
        "cert_path": "certs/client_fullchain.pem",
        "key_path": "certs/client.key",
    }
    return entry


def _make_hass(tmp_path) -> MagicMock:
    """Build a mocked hass with real PEM files on disk."""
    cert_dir = tmp_path / "certs"
    cert_dir.mkdir(exist_ok=True)
    (cert_dir / "client_fullchain.pem").write_text("CERT", encoding="utf-8")
    (cert_dir / "client.key").write_text("KEY", encoding="utf-8")

    hass = MagicMock()
    hass.data = {}
    hass.config.path = MagicMock(side_effect=lambda p: str(tmp_path / p))

    async def _exec(fn, *args):
        return fn(*args)

    hass.async_add_executor_job = MagicMock(side_effect=_exec)
    hass.config_entries.async_forward_entry_setups = AsyncMock()
    hass.config_entries.async_unload_platforms = AsyncMock(return_value=True)
    return hass


async def test_async_setup_entry(monkeypatch, tmp_path):
    """Test that setup connects, stores the client and forwards platforms."""
    hass = _make_hass(tmp_path)
    client = MagicMock()
    monkeypatch.setattr(
        integration, "connect_ac", AsyncMock(return_value=(client, 49154))
    )
    entry = _make_entry()

    assert await async_setup_entry(hass, entry) is True
    assert hass.data[DOMAIN]["test-entry"] is client
    hass.config_entries.async_forward_entry_setups.assert_awaited_once_with(
        entry, PLATFORMS
    )


async def test_async_setup_entry_connection_error(monkeypatch, tmp_path):
    """Test a failed connection raises ConfigEntryNotReady."""
    hass = _make_hass(tmp_path)
    monkeypatch.setattr(
        integration,
        "connect_ac",
        AsyncMock(side_effect=SamsungACConnectionError("unreachable")),
    )
    entry = _make_entry()

    with pytest.raises(ConfigEntryNotReady, match="Could not connect"):
        await async_setup_entry(hass, entry)

    assert DOMAIN not in hass.data


async def test_async_setup_entry_missing_cert(tmp_path):
    """Test a missing PEM file raises ConfigEntryNotReady."""
    hass = _make_hass(tmp_path)
    entry = _make_entry()
    entry.data["cert_path"] = "certs/missing.pem"

    with pytest.raises(ConfigEntryNotReady, match="Could not connect"):
        await async_setup_entry(hass, entry)


async def test_async_setup_entry_default_port(monkeypatch, tmp_path):
    """Test entries without a stored port fall back to the default."""
    hass = _make_hass(tmp_path)
    connect = AsyncMock(return_value=(MagicMock(), 49154))
    monkeypatch.setattr(integration, "connect_ac", connect)
    entry = _make_entry()
    del entry.data["port"]

    await async_setup_entry(hass, entry)

    connect.assert_awaited_once_with("192.168.1.125", 49154, "CERT", "KEY")


async def test_async_setup_entry_generates_credentials(monkeypatch, tmp_path):
    """Test entries without cert/key paths generate credentials in memory."""
    hass = _make_hass(tmp_path)
    resolve = MagicMock(return_value=("GEN_CERT", "GEN_KEY"))
    monkeypatch.setattr(integration, "resolve_credentials", resolve)
    connect = AsyncMock(return_value=(MagicMock(), 49154))
    monkeypatch.setattr(integration, "connect_ac", connect)
    entry = _make_entry()
    del entry.data["cert_path"]
    del entry.data["key_path"]

    assert await async_setup_entry(hass, entry) is True

    resolve.assert_called_once_with(None, None)
    connect.assert_awaited_once_with("192.168.1.125", 49154, "GEN_CERT", "GEN_KEY")


async def test_async_unload_entry(tmp_path):
    """Test that unloading removes the client and closes it."""
    hass = _make_hass(tmp_path)
    client = MagicMock()
    client.close = AsyncMock()
    hass.data = {DOMAIN: {"test-entry": client}}
    entry = _make_entry()

    assert await async_unload_entry(hass, entry) is True
    client.close.assert_awaited_once()
    assert "test-entry" not in hass.data[DOMAIN]


async def test_async_unload_entry_platform_failure(tmp_path):
    """Test that a failed platform unload keeps the client."""
    hass = _make_hass(tmp_path)
    hass.config_entries.async_unload_platforms = AsyncMock(return_value=False)
    client = MagicMock()
    client.close = AsyncMock()
    hass.data = {DOMAIN: {"test-entry": client}}
    entry = _make_entry()

    assert await async_unload_entry(hass, entry) is False
    client.close.assert_not_awaited()
    assert "test-entry" in hass.data[DOMAIN]
