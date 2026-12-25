"""Tests for the Samsung AC Local climate entity."""
from unittest.mock import AsyncMock, MagicMock

from homeassistant.components.climate import HVACMode
from homeassistant.const import UnitOfTemperature

from custom_components.samsung_ac_local.climate import (
    SUPPORTED_MODES,
    SamsungACClimate,
    async_setup_entry,
)
from custom_components.samsung_ac_local.const import DOMAIN, URI_PROPERTY


def _make_entity() -> SamsungACClimate:
    """Create a climate entity with a mocked API client."""
    client = MagicMock()
    client.put_resource = AsyncMock()
    client.get_resource = AsyncMock(
        return_value={"hvac_mode": "cool", "target_temperature": 21.5}
    )
    return SamsungACClimate(client, "entry-id", "Test AC")


async def test_async_setup_entry():
    """Test that the platform sets up one climate entity."""
    hass = MagicMock()
    client = MagicMock()
    hass.data = {DOMAIN: {"entry-id": client}}
    entry = MagicMock()
    entry.entry_id = "entry-id"
    entry.title = "Test AC"
    add_entities = MagicMock()

    await async_setup_entry(hass, entry, add_entities)

    entities = add_entities.call_args[0][0]
    assert len(entities) == 1
    assert entities[0].name == "Test AC"


def test_entity_defaults():
    """Test the default state of the entity."""
    entity = _make_entity()

    assert entity.name == "Test AC"
    assert entity.unique_id == "entry-id-climate"
    assert entity.hvac_mode == HVACMode.OFF
    assert entity.hvac_modes == SUPPORTED_MODES
    assert entity.target_temperature == 24.0
    assert entity.temperature_unit == UnitOfTemperature.CELSIUS


async def test_set_hvac_mode_success():
    """Test setting a valid HVAC mode."""
    entity = _make_entity()

    await entity.async_set_hvac_mode(HVACMode.COOL)

    entity._client.put_resource.assert_awaited_once_with(
        f"{URI_PROPERTY}/hvac_mode", b'{"hvac_mode": "cool"}'
    )
    assert entity.hvac_mode == HVACMode.COOL


async def test_set_hvac_mode_failure():
    """Test that a failed mode change leaves the state untouched."""
    entity = _make_entity()
    entity._client.put_resource = AsyncMock(side_effect=RuntimeError("offline"))

    await entity.async_set_hvac_mode(HVACMode.HEAT)

    assert entity.hvac_mode == HVACMode.OFF


async def test_set_temperature_success():
    """Test setting the target temperature."""
    entity = _make_entity()

    await entity.async_set_temperature(temperature=22.5)

    entity._client.put_resource.assert_awaited_once_with(
        f"{URI_PROPERTY}/target_temperature", b'{"target_temperature": 22.5}'
    )
    assert entity.target_temperature == 22.5


async def test_set_temperature_without_key():
    """Test that setting temperature without a value is a no-op."""
    entity = _make_entity()

    await entity.async_set_temperature(humidity=50)

    entity._client.put_resource.assert_not_awaited()
    assert entity.target_temperature == 24.0


async def test_set_temperature_failure():
    """Test that a failed temperature change leaves the state untouched."""
    entity = _make_entity()
    entity._client.put_resource = AsyncMock(side_effect=RuntimeError("offline"))

    await entity.async_set_temperature(temperature=22.5)

    assert entity.target_temperature == 24.0


async def test_async_update_success():
    """Test a full state update from the device."""
    entity = _make_entity()

    await entity.async_update()

    assert entity.hvac_mode == HVACMode.COOL
    assert entity.target_temperature == 21.5


async def test_async_update_invalid_temperature():
    """Test that an invalid temperature value is ignored."""
    entity = _make_entity()
    entity._client.get_resource = AsyncMock(
        return_value={"target_temperature": "not-a-number", "hvac_mode": "heat"}
    )

    await entity.async_update()

    assert entity.target_temperature == 24.0
    assert entity.hvac_mode == HVACMode.HEAT


async def test_async_update_failure():
    """Test that a failing update does not raise."""
    entity = _make_entity()
    entity._client.get_resource = AsyncMock(side_effect=RuntimeError("offline"))

    await entity.async_update()

    assert entity.hvac_mode == HVACMode.OFF
