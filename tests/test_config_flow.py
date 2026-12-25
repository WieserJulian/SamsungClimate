"""Tests for the Samsung AC Local config flow."""
from unittest.mock import MagicMock

from custom_components.samsung_ac_local.config_flow import (
    USER_SCHEMA,
    SamsungACLocalConfigFlow,
)


def _make_flow() -> SamsungACLocalConfigFlow:
    """Create a config flow instance with mocked flow-result methods."""
    flow = SamsungACLocalConfigFlow()
    flow.hass = MagicMock()
    flow.async_show_form = MagicMock(return_value={"type": "form"})
    flow.async_create_entry = MagicMock(return_value={"type": "create_entry"})
    flow.async_abort = MagicMock(return_value={"type": "abort"})
    return flow


async def test_user_step_shows_form():
    """Test that the user step shows the input form."""
    flow = _make_flow()

    result = await flow.async_step_user(None)

    assert result == {"type": "form"}
    flow.async_show_form.assert_called_once_with(step_id="user", data_schema=USER_SCHEMA)


async def test_user_step_creates_entry():
    """Test that valid user input creates a config entry."""
    flow = _make_flow()
    user_input = {
        "host": "192.168.1.125",
        "cert_path": "/config/certs/client_fullchain.pem",
        "key_path": "/config/certs/client.key",
    }

    result = await flow.async_step_user(user_input)

    assert result == {"type": "create_entry"}
    flow.async_create_entry.assert_called_once_with(
        title="Samsung AC (192.168.1.125)", data=user_input
    )


async def test_user_schema_validates_input():
    """Test that the user schema accepts the expected fields."""
    validated = USER_SCHEMA(
        {"host": "192.168.1.125", "cert_path": "c.pem", "key_path": "k.key"}
    )

    assert validated["host"] == "192.168.1.125"


async def test_reauth_step_goes_to_confirm():
    """Test that the reauth step forwards to the confirm step."""
    flow = _make_flow()

    result = await flow.async_step_reauth({"host": "192.168.1.125"})

    assert result == {"type": "form"}
    flow.async_show_form.assert_called_once_with(
        step_id="reauth_confirm", data_schema=USER_SCHEMA
    )


async def test_reauth_confirm_updates_entry():
    """Test that reauth input updates the entry and aborts."""
    flow = _make_flow()
    entry = MagicMock()
    flow._get_reauth_entry = MagicMock(return_value=entry)
    user_input = {"host": "192.168.1.125", "cert_path": "c.pem", "key_path": "k.key"}

    result = await flow.async_step_reauth_confirm(user_input)

    assert result == {"type": "abort"}
    flow.hass.config_entries.async_update_entry.assert_called_once_with(
        entry, data=user_input
    )
    flow.async_abort.assert_called_once_with(reason="reauth_successful")
