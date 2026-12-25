"""Tests for the Samsung AC Local config flow."""

from unittest.mock import AsyncMock, MagicMock

import pytest
import voluptuous as vol
from homeassistant.data_entry_flow import AbortFlow

from custom_components.samsung_ac_local import config_flow as cf_module
from custom_components.samsung_ac_local.api import (
    SamsungACConnectionError,
    SamsungACError,
)
from custom_components.samsung_ac_local.config_flow import (
    USER_SCHEMA,
    SamsungACLocalConfigFlow,
)
from custom_components.samsung_ac_local.const import CONF_PORT

DEVICE = {"di": "3964ee8d-159a-59d2-bbf1-be831c4bd303", "n": "Samsung Room A/C"}

USER_INPUT = {
    "host": "192.168.1.125",
    "cert_path": "certs/client_fullchain.pem",
    "key_path": "certs/client.key",
}


def _make_flow(tmp_path) -> SamsungACLocalConfigFlow:
    """Create a config flow with mocked hass and result methods."""
    flow = SamsungACLocalConfigFlow()
    flow.hass = MagicMock()
    flow.hass.config.path = MagicMock(side_effect=lambda p: str(tmp_path / p))

    async def _exec(fn, *args):
        return fn(*args)

    flow.hass.async_add_executor_job = MagicMock(side_effect=_exec)
    flow.async_show_form = MagicMock(return_value={"type": "form"})
    flow.async_create_entry = MagicMock(return_value={"type": "create_entry"})
    flow.async_abort = MagicMock(return_value={"type": "abort"})
    flow.async_set_unique_id = AsyncMock()
    flow._abort_if_unique_id_configured = MagicMock()
    return flow


def _make_client(device: dict | None = DEVICE, port: int = 49154) -> MagicMock:
    """Build a mocked connected client."""
    client = MagicMock()
    client.device = device if device is not None else {}
    client.close = AsyncMock()
    return client


@pytest.fixture()
def pem_files(tmp_path):
    """Create PEM files for the flow to read."""
    cert_dir = tmp_path / "certs"
    cert_dir.mkdir()
    (cert_dir / "client_fullchain.pem").write_text("CERT", encoding="utf-8")
    (cert_dir / "client.key").write_text("KEY", encoding="utf-8")
    return tmp_path


async def test_user_step_shows_form(tmp_path):
    """Test that the user step shows the input form."""
    flow = _make_flow(tmp_path)

    result = await flow.async_step_user(None)

    assert result == {"type": "form"}
    flow.async_show_form.assert_called_once_with(step_id="user", data_schema=USER_SCHEMA)


async def test_user_step_creates_entry(monkeypatch, pem_files):
    """Test verified input creates an entry titled after the device."""
    flow = _make_flow(pem_files)
    monkeypatch.setattr(cf_module, "connect_ac", AsyncMock(return_value=(_make_client(), 49154)))

    result = await flow.async_step_user(dict(USER_INPUT))

    assert result == {"type": "create_entry"}
    flow.async_set_unique_id.assert_awaited_once_with(DEVICE["di"])
    flow._abort_if_unique_id_configured.assert_called_once()
    flow.async_create_entry.assert_called_once_with(
        title="Samsung Room A/C",
        data={**USER_INPUT, CONF_PORT: 49154},
    )


async def test_user_step_saves_fallback_port(monkeypatch, pem_files):
    """Test the port that actually worked is stored in the entry."""
    flow = _make_flow(pem_files)
    monkeypatch.setattr(
        cf_module, "connect_ac", AsyncMock(return_value=(_make_client(), 49155))
    )

    await flow.async_step_user(dict(USER_INPUT))

    flow.async_create_entry.assert_called_once()
    _, kwargs = flow.async_create_entry.call_args
    assert kwargs["data"][CONF_PORT] == 49155


async def test_user_step_title_falls_back_to_host(monkeypatch, pem_files):
    """Test a device without a name gets a host-based title."""
    flow = _make_flow(pem_files)
    client = _make_client(device={"di": None})
    monkeypatch.setattr(cf_module, "connect_ac", AsyncMock(return_value=(client, 49154)))

    await flow.async_step_user(dict(USER_INPUT))

    flow.async_set_unique_id.assert_awaited_once_with("192.168.1.125")
    _, kwargs = flow.async_create_entry.call_args
    assert kwargs["title"] == "Samsung AC (192.168.1.125)"


async def test_user_step_connection_error(monkeypatch, pem_files):
    """Test a failed DTLS connection re-shows the form with an error."""
    flow = _make_flow(pem_files)
    monkeypatch.setattr(
        cf_module,
        "connect_ac",
        AsyncMock(side_effect=SamsungACConnectionError("no route")),
    )

    result = await flow.async_step_user(dict(USER_INPUT))

    assert result == {"type": "form"}
    _, kwargs = flow.async_show_form.call_args
    assert kwargs["errors"] == {"base": "cannot_connect"}
    flow.async_create_entry.assert_not_called()


async def test_user_step_missing_cert_file(pem_files):
    """Test a missing PEM file is reported as a connection error."""
    flow = _make_flow(pem_files)
    user_input = dict(USER_INPUT, cert_path="certs/missing.pem")

    result = await flow.async_step_user(user_input)

    assert result == {"type": "form"}
    _, kwargs = flow.async_show_form.call_args
    assert kwargs["errors"] == {"base": "cannot_connect"}


async def test_user_step_already_configured(monkeypatch, pem_files):
    """Test a duplicate device aborts the flow."""
    flow = _make_flow(pem_files)
    monkeypatch.setattr(cf_module, "connect_ac", AsyncMock(return_value=(_make_client(), 49154)))
    flow._abort_if_unique_id_configured.side_effect = AbortFlow("already_configured")

    with pytest.raises(AbortFlow):
        await flow.async_step_user(dict(USER_INPUT))

    flow.async_create_entry.assert_not_called()


def test_user_schema_defaults_and_coercion():
    """Test the schema defaults the port and coerces string input."""
    validated = USER_SCHEMA(
        {"host": "192.168.1.125", "cert_path": "c.pem", "key_path": "k.key", "port": "49155"}
    )

    assert validated[CONF_PORT] == 49155

    with pytest.raises(vol.Invalid):
        USER_SCHEMA({"host": "h", "cert_path": "c.pem", "key_path": "k.key", "port": 99999})


async def test_reauth_step_goes_to_confirm(tmp_path):
    """Test that the reauth step forwards to the confirm step."""
    flow = _make_flow(tmp_path)

    result = await flow.async_step_reauth({"host": "192.168.1.125"})

    assert result == {"type": "form"}
    flow.async_show_form.assert_called_once_with(
        step_id="reauth_confirm", data_schema=USER_SCHEMA
    )


async def test_reauth_confirm_updates_entry(monkeypatch, pem_files):
    """Test that valid reauth input updates the entry and aborts."""
    flow = _make_flow(pem_files)
    entry = MagicMock()
    flow._get_reauth_entry = MagicMock(return_value=entry)
    monkeypatch.setattr(cf_module, "connect_ac", AsyncMock(return_value=(_make_client(), 49154)))

    result = await flow.async_step_reauth_confirm(dict(USER_INPUT))

    assert result == {"type": "abort"}
    flow.hass.config_entries.async_update_entry.assert_called_once_with(
        entry, data={**USER_INPUT, CONF_PORT: 49154}
    )
    flow.async_abort.assert_called_once_with(reason="reauth_successful")


async def test_reauth_confirm_error(monkeypatch, pem_files):
    """Test a failing reauth re-shows the confirm form."""
    flow = _make_flow(pem_files)
    monkeypatch.setattr(
        cf_module,
        "connect_ac",
        AsyncMock(side_effect=SamsungACError("device gone")),
    )

    result = await flow.async_step_reauth_confirm(dict(USER_INPUT))

    assert result == {"type": "form"}
    _, kwargs = flow.async_show_form.call_args
    assert kwargs["errors"] == {"base": "cannot_connect"}
