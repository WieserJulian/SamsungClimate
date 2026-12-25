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
from custom_components.samsung_ac_local.discovery import DiscoveredAC

DEVICE = {"di": "3964ee8d-159a-59d2-bbf1-be831c4bd303", "n": "Samsung Room A/C"}

USER_INPUT = {
    "host": "192.168.1.125",
    "cert_path": "certs/client_fullchain.pem",
    "key_path": "certs/client.key",
}

DEVICE_A = DiscoveredAC(
    host="192.168.1.125",
    port=49154,
    di="di-a",
    name="Samsung Room A/C",
    model="AR50F24C1AHNEU",
)
DEVICE_B = DiscoveredAC(
    host="192.168.1.126",
    port=49155,
    di="di-b",
    name=None,
    model=None,
)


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


# --- auto-generated credentials ----------------------------------------------


async def test_user_step_generates_credentials_when_blank(monkeypatch, tmp_path):
    """Test blank cert/key fields generate credentials in memory."""
    flow = _make_flow(tmp_path)
    resolve = MagicMock(return_value=("GEN_CERT", "GEN_KEY"))
    monkeypatch.setattr(cf_module, "resolve_credentials", resolve)
    connect = AsyncMock(return_value=(_make_client(), 49154))
    monkeypatch.setattr(cf_module, "connect_ac", connect)

    await flow.async_step_user({"host": "192.168.1.125"})

    resolve.assert_called_once_with(None, None)
    connect.assert_awaited_once_with("192.168.1.125", 49154, "GEN_CERT", "GEN_KEY")
    flow.async_create_entry.assert_called_once_with(
        title="Samsung Room A/C",
        data={"host": "192.168.1.125", CONF_PORT: 49154},
    )


async def test_user_step_strips_whitespace(monkeypatch, tmp_path):
    """Test surrounding whitespace in input fields is removed."""
    flow = _make_flow(tmp_path)
    resolve = MagicMock(return_value=("C", "K"))
    monkeypatch.setattr(cf_module, "resolve_credentials", resolve)
    connect = AsyncMock(return_value=(_make_client(), 49154))
    monkeypatch.setattr(cf_module, "connect_ac", connect)

    await flow.async_step_user(
        {"host": "  192.168.1.125  ", "cert_path": " c.pem ", "key_path": " k.key "}
    )

    resolve.assert_called_once_with(str(tmp_path / "c.pem"), str(tmp_path / "k.key"))
    connect.assert_awaited_once_with("192.168.1.125", 49154, "C", "K")


async def test_user_step_cert_key_mismatch(monkeypatch, tmp_path):
    """Test a half-filled cert/key pair is rejected on both fields."""
    flow = _make_flow(tmp_path)

    result = await flow.async_step_user({"host": "1.2.3.4", "cert_path": "c.pem"})

    assert result == {"type": "form"}
    _, kwargs = flow.async_show_form.call_args
    assert kwargs["errors"] == {
        "cert_path": "cert_key_mismatch",
        "key_path": "cert_key_mismatch",
    }
    flow.async_create_entry.assert_not_called()


async def test_user_step_key_only_mismatch(monkeypatch, tmp_path):
    """Test the mismatch is caught from the key side too."""
    flow = _make_flow(tmp_path)

    await flow.async_step_user({"host": "1.2.3.4", "key_path": "k.key"})

    _, kwargs = flow.async_show_form.call_args
    assert kwargs["errors"] == {
        "cert_path": "cert_key_mismatch",
        "key_path": "cert_key_mismatch",
    }


# --- network auto-detection ---------------------------------------------------


async def test_user_step_blank_host_uses_single_discovery(monkeypatch, tmp_path):
    """Test a blank host field discovers exactly one AC and uses it."""
    flow = _make_flow(tmp_path)
    discover = MagicMock(return_value=[DEVICE_A])
    monkeypatch.setattr(cf_module, "discover_air_conditioners", discover)
    monkeypatch.setattr(
        cf_module, "resolve_credentials", MagicMock(return_value=("C", "K"))
    )
    connect = AsyncMock(return_value=(_make_client(), 49154))
    monkeypatch.setattr(cf_module, "connect_ac", connect)

    await flow.async_step_user({"port": 49154})

    discover.assert_called_once()
    connect.assert_awaited_once_with("192.168.1.125", 49154, "C", "K")
    flow.async_create_entry.assert_called_once_with(
        title="Samsung Room A/C",
        data={"host": "192.168.1.125", CONF_PORT: 49154},
    )


async def test_user_step_discovery_finds_nothing(monkeypatch, tmp_path):
    """Test an empty discovery result re-shows the form with an error."""
    flow = _make_flow(tmp_path)
    monkeypatch.setattr(
        cf_module, "discover_air_conditioners", MagicMock(return_value=[])
    )

    result = await flow.async_step_user({"port": 49154})

    assert result == {"type": "form"}
    _, kwargs = flow.async_show_form.call_args
    assert kwargs["errors"] == {"base": "no_devices_found"}
    flow.async_create_entry.assert_not_called()


async def test_user_step_discovery_multiple_shows_picker(monkeypatch, tmp_path):
    """Test several discovered ACs lead to a pick step."""
    flow = _make_flow(tmp_path)
    monkeypatch.setattr(
        cf_module,
        "discover_air_conditioners",
        MagicMock(return_value=[DEVICE_A, DEVICE_B]),
    )

    result = await flow.async_step_user({"port": 49154})

    assert result == {"type": "form"}
    _, kwargs = flow.async_show_form.call_args
    assert kwargs["step_id"] == "pick_device"
    assert kwargs["description_placeholders"] == {"count": "2"}
    assert flow._discovered == [DEVICE_A, DEVICE_B]


async def test_pick_device_selects_and_finishes(monkeypatch, tmp_path):
    """Test picking a device connects to it and stores the entry."""
    flow = _make_flow(tmp_path)
    flow._discovered = [DEVICE_A, DEVICE_B]
    flow._discovery_input = {"port": 49154}
    monkeypatch.setattr(
        cf_module, "resolve_credentials", MagicMock(return_value=("C", "K"))
    )
    connect = AsyncMock(return_value=(_make_client(), 49155))
    monkeypatch.setattr(cf_module, "connect_ac", connect)

    form = await flow.async_step_pick_device(None)
    assert form == {"type": "form"}
    _, form_kwargs = flow.async_show_form.call_args
    assert form_kwargs["step_id"] == "pick_device"
    assert form_kwargs["description_placeholders"] == {"count": "2"}

    result = await flow.async_step_pick_device({"host": "192.168.1.126"})

    assert result == {"type": "create_entry"}
    connect.assert_awaited_once_with("192.168.1.126", 49155, "C", "K")
    _, kwargs = flow.async_create_entry.call_args
    assert kwargs["data"] == {"host": "192.168.1.126", CONF_PORT: 49155}
    assert flow._discovered is None
    assert flow._discovery_input is None


async def test_pick_device_without_saved_input(monkeypatch, tmp_path):
    """Test a pick still works when the discovery input state is gone."""
    flow = _make_flow(tmp_path)
    flow._discovered = [DEVICE_A]
    flow._discovery_input = None
    monkeypatch.setattr(
        cf_module, "resolve_credentials", MagicMock(return_value=("C", "K"))
    )
    monkeypatch.setattr(
        cf_module, "connect_ac", AsyncMock(return_value=(_make_client(), 49154))
    )

    result = await flow.async_step_pick_device({"host": "192.168.1.125"})

    assert result == {"type": "create_entry"}
    _, kwargs = flow.async_create_entry.call_args
    assert kwargs["data"] == {"host": "192.168.1.125", CONF_PORT: 49154}


async def test_pick_device_lost_state_falls_back(tmp_path):
    """Test a pick step without discovery state restarts at the user form."""
    flow = _make_flow(tmp_path)

    result = await flow.async_step_pick_device(None)

    assert result == {"type": "form"}
    _, kwargs = flow.async_show_form.call_args
    assert kwargs["step_id"] == "user"


async def test_pick_device_unknown_host_falls_back(tmp_path):
    """Test a selection outside the discovery results restarts the flow."""
    flow = _make_flow(tmp_path)
    flow._discovered = [DEVICE_A]

    result = await flow.async_step_pick_device({"host": "10.9.9.9"})

    assert result == {"type": "form"}
    _, kwargs = flow.async_show_form.call_args
    assert kwargs["step_id"] == "user"


async def test_pick_device_reauth_updates_entry(monkeypatch, tmp_path):
    """Test picking during reauth updates the entry instead of creating."""
    flow = _make_flow(tmp_path)
    entry = MagicMock()
    flow._get_reauth_entry = MagicMock(return_value=entry)
    flow._discovered = [DEVICE_A]
    flow._discovery_input = {"port": 49154}
    flow._discovery_reauth = True
    monkeypatch.setattr(
        cf_module, "resolve_credentials", MagicMock(return_value=("C", "K"))
    )
    monkeypatch.setattr(
        cf_module, "connect_ac", AsyncMock(return_value=(_make_client(), 49154))
    )

    result = await flow.async_step_pick_device({"host": "192.168.1.125"})

    assert result == {"type": "abort"}
    flow.hass.config_entries.async_update_entry.assert_called_once_with(
        entry, data={"host": "192.168.1.125", CONF_PORT: 49154}
    )
    flow.async_abort.assert_called_once_with(reason="reauth_successful")


async def test_reauth_blank_host_discovers_single(monkeypatch, tmp_path):
    """Test reauth with a blank host runs discovery and updates the entry."""
    flow = _make_flow(tmp_path)
    entry = MagicMock()
    flow._get_reauth_entry = MagicMock(return_value=entry)
    monkeypatch.setattr(
        cf_module, "discover_air_conditioners", MagicMock(return_value=[DEVICE_A])
    )
    monkeypatch.setattr(
        cf_module, "resolve_credentials", MagicMock(return_value=("C", "K"))
    )
    monkeypatch.setattr(
        cf_module, "connect_ac", AsyncMock(return_value=(_make_client(), 49154))
    )

    result = await flow.async_step_reauth_confirm({})

    assert result == {"type": "abort"}
    flow.hass.config_entries.async_update_entry.assert_called_once_with(
        entry, data={"host": "192.168.1.125", CONF_PORT: 49154}
    )
