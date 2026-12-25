"""Tests for the Samsung AC climate platform."""

from unittest.mock import AsyncMock, MagicMock

import pytest
from homeassistant.components.climate import HVACMode, PRESET_NONE
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import UpdateFailed

from custom_components.samsung_ac_local.api import SamsungACError
from custom_components.samsung_ac_local.climate import (
    DEFAULT_MAX_TEMP,
    DEFAULT_MIN_TEMP,
    DEFAULT_STEP,
    SamsungACClimate,
    SamsungACCoordinator,
    _number,
    _quantize,
    _temperature_item,
    async_setup_entry,
)
from custom_components.samsung_ac_local.const import (
    DOMAIN,
    FIELD_CURRENT,
    FIELD_DESIRED,
    FIELD_INCREMENT,
    FIELD_ITEMS,
    FIELD_ITEM_ID,
    FIELD_MAXIMUM,
    FIELD_MINIMUM,
    FIELD_MODES,
    FIELD_POWER,
    FIELD_SUPPORTED_MODES,
    FIELD_WORKING_MODE,
    PATH_MODE,
    PATH_POWER,
    PATH_PRESET,
    PATH_TEMPERATURES,
    PATH_WIND_DIRECTION,
    PATH_WIND_STRENGTH,
)


def _resources() -> dict[str, dict]:
    """Realistic coordinator data matching the AC's reported payloads."""
    return {
        PATH_POWER: {FIELD_POWER: "On"},
        PATH_MODE: {
            FIELD_WORKING_MODE: "Cool",
            FIELD_SUPPORTED_MODES: ["Auto", "Cool", "Dry", "Fan", "Heat"],
        },
        PATH_PRESET: {
            FIELD_MODES: "Off",
            FIELD_SUPPORTED_MODES: ["Off", "Sleep", "Quiet", "Smart", "Speed"],
        },
        PATH_TEMPERATURES: {
            FIELD_ITEMS: [
                {
                    FIELD_ITEM_ID: "0",
                    FIELD_CURRENT: "21.0",
                    FIELD_DESIRED: "25.0",
                    FIELD_MINIMUM: "16",
                    FIELD_MAXIMUM: "30",
                    FIELD_INCREMENT: "1",
                }
            ]
        },
        PATH_WIND_STRENGTH: {
            FIELD_MODES: "3",
            FIELD_SUPPORTED_MODES: ["0", "1", "2", "3", "4"],
        },
        PATH_WIND_DIRECTION: {
            FIELD_MODES: "Up_And_Low",
            FIELD_SUPPORTED_MODES: ["Fix", "Up_And_Low", "Left_And_Right", "All"],
        },
    }


def _make_coordinator(resources: dict[str, dict] | None = None) -> SamsungACCoordinator:
    """Build a coordinator with mocked client and preloaded data."""
    hass = MagicMock()
    client = MagicMock()
    client.get_resource = AsyncMock()
    client.set_resource = AsyncMock()
    client.device_info = {}
    coordinator = SamsungACCoordinator(hass, client)
    coordinator.async_request_refresh = AsyncMock()
    coordinator.last_update_success = True
    if resources is not None:
        coordinator.data = resources
    return coordinator


def _make_entity(resources: dict[str, dict] | None = None) -> SamsungACClimate:
    """Build a climate entity with preloaded coordinator data."""
    coordinator = _make_coordinator(resources)
    entry = MagicMock()
    entry.entry_id = "entry-id"
    entity = SamsungACClimate(coordinator, coordinator.client, entry)
    entity.async_write_ha_state = MagicMock()
    return entity


async def test_coordinator_update_all_ok():
    """Test a full poll returns every resource."""
    resources = _resources()
    coordinator = _make_coordinator()
    coordinator.client.get_resource.side_effect = lambda path: resources[path]

    data = await coordinator._async_update_data()

    assert set(data) == set(resources)


async def test_coordinator_update_partial_failure_keeps_previous():
    """Test a failing resource keeps its last known payload."""
    resources = _resources()
    previous = _resources()
    broken_path = PATH_WIND_DIRECTION
    coordinator = _make_coordinator(previous)

    async def _get(path):
        if path == broken_path:
            raise SamsungACError("boom")
        return dict(resources[path], marker=path)

    coordinator.client.get_resource.side_effect = _get

    data = await coordinator._async_update_data()

    assert data[broken_path] == previous[broken_path]
    assert data[PATH_POWER]["marker"] == PATH_POWER


async def test_coordinator_update_all_fail():
    """Test a poll where nothing can be read raises UpdateFailed."""
    coordinator = _make_coordinator()
    coordinator.client.get_resource.side_effect = SamsungACError("offline")

    with pytest.raises(UpdateFailed):
        await coordinator._async_update_data()


async def test_async_setup_entry(monkeypatch):
    """Test the platform adds one climate entity."""
    monkeypatch.setattr(
        SamsungACCoordinator, "async_config_entry_first_refresh", AsyncMock()
    )
    hass = MagicMock()
    hass.data = {DOMAIN: {"entry-id": MagicMock()}}
    entry = MagicMock()
    entry.entry_id = "entry-id"
    add_entities = MagicMock()

    await async_setup_entry(hass, entry, add_entities)

    entities = add_entities.call_args[0][0]
    assert len(entities) == 1
    assert isinstance(entities[0], SamsungACClimate)
    assert entities[0].unique_id == "entry-id-climate"


def test_entity_state_from_device():
    """Test every property mapped from real device payloads."""
    entity = _make_entity(_resources())

    assert entity.hvac_mode == HVACMode.COOL
    assert entity.preset_mode == PRESET_NONE
    assert entity.fan_mode == "high"
    assert entity.swing_mode == "vertical"
    assert entity.current_temperature == 21.0
    assert entity.target_temperature == 25.0
    assert entity.min_temp == 16.0
    assert entity.max_temp == 30.0
    assert entity.target_temperature_step == 1.0
    assert entity.available is True


def test_entity_defaults_without_data():
    """Test sensible defaults when the device reports nothing usable."""
    entity = _make_entity({})

    assert entity.hvac_mode == HVACMode.AUTO
    assert entity.preset_mode == PRESET_NONE
    assert entity.fan_mode is None
    assert entity.swing_mode is None
    assert entity.current_temperature is None
    assert entity.target_temperature is None
    assert entity.min_temp == DEFAULT_MIN_TEMP
    assert entity.max_temp == DEFAULT_MAX_TEMP
    assert entity.target_temperature_step == DEFAULT_STEP
    assert entity.device_info is None


def test_entity_hvac_off_from_power():
    """Test the power resource drives the OFF state."""
    resources = _resources()
    resources[PATH_POWER][FIELD_POWER] = "Off"
    entity = _make_entity(resources)

    assert entity.hvac_mode == HVACMode.OFF


def test_entity_hvac_unknown_mode_falls_back_to_auto():
    """Test an unmapped working mode falls back to auto."""
    resources = _resources()
    resources[PATH_MODE][FIELD_WORKING_MODE] = "Mystery"
    entity = _make_entity(resources)

    assert entity.hvac_mode == HVACMode.AUTO


def test_entity_preset_and_unknown_codes():
    """Test preset lowering and unknown fan/swing codes."""
    resources = _resources()
    resources[PATH_PRESET][FIELD_MODES] = "Sleep"
    resources[PATH_WIND_STRENGTH][FIELD_MODES] = "9"
    resources[PATH_WIND_DIRECTION][FIELD_MODES] = "Sideways"
    entity = _make_entity(resources)

    assert entity.preset_mode == "sleep"
    assert entity.fan_mode is None
    assert entity.swing_mode is None


def test_entity_available_follows_coordinator():
    """Test availability mirrors the coordinator success flag."""
    entity = _make_entity(_resources())
    entity.coordinator.last_update_success = False

    assert entity.available is False


def test_entity_device_info():
    """Test device registry info comes from the client."""
    entity = _make_entity(_resources())
    entity.client.device_info = {"identifiers": {(DOMAIN, "dev-1")}, "name": "AC"}

    assert entity.device_info["name"] == "AC"


def test_update_options_from_supported_modes():
    """Test mode lists are rebuilt from the device's supportedModes."""
    entity = _make_entity(_resources())

    entity._update_options()

    assert entity._attr_hvac_modes == [
        HVACMode.OFF,
        HVACMode.AUTO,
        HVACMode.COOL,
        HVACMode.DRY,
        HVACMode.FAN_ONLY,
        HVACMode.HEAT,
    ]
    assert entity._attr_preset_modes == ["none", "sleep", "quiet", "smart", "speed"]
    assert entity._attr_fan_modes == ["auto", "low", "medium", "high", "turbo"]
    assert entity._attr_swing_modes == ["off", "vertical", "horizontal", "both"]


def test_update_options_keeps_defaults_when_empty():
    """Test empty supportedModes leave the default mode lists alone."""
    entity = _make_entity({})

    entity._update_options()

    assert HVACMode.COOL in entity._attr_hvac_modes
    assert entity._attr_preset_modes == [PRESET_NONE]
    assert "high" in entity._attr_fan_modes
    assert "vertical" in entity._attr_swing_modes


async def test_async_added_to_hass_registers_listener():
    """Test the entity subscribes to coordinator updates."""
    entity = _make_entity(_resources())
    entity.coordinator.async_add_listener = MagicMock(return_value=lambda: None)

    await entity.async_added_to_hass()

    entity.coordinator.async_add_listener.assert_called_once()


def test_handle_coordinator_update_writes_state():
    """Test coordinator updates trigger a state write."""
    entity = _make_entity(_resources())

    entity._handle_coordinator_update()

    entity.async_write_ha_state.assert_called_once()


async def test_set_hvac_mode_off():
    """Test turning the AC off writes the power resource."""
    entity = _make_entity(_resources())

    await entity.async_set_hvac_mode(HVACMode.OFF)

    entity.client.set_resource.assert_awaited_once_with(PATH_POWER, {FIELD_POWER: "Off"})
    entity.coordinator.async_request_refresh.assert_awaited_once()


async def test_set_hvac_mode_from_off_turns_on_first():
    """Test selecting a mode while off powers the AC on first."""
    resources = _resources()
    resources[PATH_POWER][FIELD_POWER] = "Off"
    entity = _make_entity(resources)

    await entity.async_set_hvac_mode(HVACMode.HEAT)

    assert entity.client.set_resource.await_args_list == [
        ((PATH_POWER, {FIELD_POWER: "On"}),),
        ((PATH_MODE, {FIELD_MODES: ["Heat"]}),),
    ]


async def test_set_hvac_mode_when_on_skips_power():
    """Test changing mode while on writes only the mode resource."""
    entity = _make_entity(_resources())

    await entity.async_set_hvac_mode(HVACMode.DRY)

    entity.client.set_resource.assert_awaited_once_with(PATH_MODE, {FIELD_MODES: ["Dry"]})


async def test_set_hvac_mode_without_device_mapping():
    """Test a mode with no device equivalent only touches power when off."""
    resources = _resources()
    resources[PATH_POWER][FIELD_POWER] = "On"
    entity = _make_entity(resources)

    await entity.async_set_hvac_mode(HVACMode.HEAT_COOL)

    entity.client.set_resource.assert_not_awaited()


async def test_turn_on_and_off():
    """Test the turn on/off services write the power resource."""
    entity = _make_entity(_resources())

    await entity.async_turn_on()
    entity.client.set_resource.assert_awaited_with(PATH_POWER, {FIELD_POWER: "On"})

    await entity.async_turn_off()
    entity.client.set_resource.assert_awaited_with(PATH_POWER, {FIELD_POWER: "Off"})


async def test_set_temperature_quantized():
    """Test the target temperature snaps to the device increment."""
    entity = _make_entity(_resources())

    await entity.async_set_temperature(temperature=22.4)

    entity.client.set_resource.assert_awaited_once_with(
        PATH_TEMPERATURES,
        {FIELD_ITEMS: [{FIELD_ITEM_ID: "0", FIELD_DESIRED: "22"}]},
    )


async def test_set_temperature_clamped_to_range():
    """Test out-of-range targets clamp to min/max."""
    entity = _make_entity(_resources())

    await entity.async_set_temperature(temperature=99)
    entity.client.set_resource.assert_awaited_with(
        PATH_TEMPERATURES,
        {FIELD_ITEMS: [{FIELD_ITEM_ID: "0", FIELD_DESIRED: "30"}]},
    )

    await entity.async_set_temperature(temperature=1)
    entity.client.set_resource.assert_awaited_with(
        PATH_TEMPERATURES,
        {FIELD_ITEMS: [{FIELD_ITEM_ID: "0", FIELD_DESIRED: "16"}]},
    )


async def test_set_temperature_without_value_is_noop():
    """Test setting temperature without a value does nothing."""
    entity = _make_entity(_resources())

    await entity.async_set_temperature(humidity=50)

    entity.client.set_resource.assert_not_awaited()


async def test_set_temperature_zero_increment_uses_default_step():
    """Test a zero increment falls back to whole degrees."""
    resources = _resources()
    resources[PATH_TEMPERATURES][FIELD_ITEMS][0][FIELD_INCREMENT] = "0"
    entity = _make_entity(resources)

    await entity.async_set_temperature(temperature=22.6)

    entity.client.set_resource.assert_awaited_once_with(
        PATH_TEMPERATURES,
        {FIELD_ITEMS: [{FIELD_ITEM_ID: "0", FIELD_DESIRED: "23"}]},
    )


async def test_set_fan_swing_preset_modes():
    """Test fan, swing and preset setters translate to device codes."""
    entity = _make_entity(_resources())

    await entity.async_set_fan_mode("low")
    entity.client.set_resource.assert_awaited_with(PATH_WIND_STRENGTH, {FIELD_MODES: "1"})

    await entity.async_set_swing_mode("both")
    entity.client.set_resource.assert_awaited_with(PATH_WIND_DIRECTION, {FIELD_MODES: "All"})

    await entity.async_set_preset_mode("quiet")
    entity.client.set_resource.assert_awaited_with(PATH_PRESET, {FIELD_MODES: "Quiet"})


async def test_set_preset_none():
    """Test clearing the preset writes the device's Off value."""
    entity = _make_entity(_resources())

    await entity.async_set_preset_mode(PRESET_NONE)
    entity.client.set_resource.assert_awaited_with(PATH_PRESET, {FIELD_MODES: "Off"})

    await entity.async_set_preset_mode(None)
    entity.client.set_resource.assert_awaited_with(PATH_PRESET, {FIELD_MODES: "Off"})


async def test_set_error_becomes_home_assistant_error():
    """Test client errors surface as HomeAssistantError."""
    entity = _make_entity(_resources())
    entity.client.set_resource.side_effect = SamsungACError("device refused")

    with pytest.raises(HomeAssistantError, match="Could not set power"):
        await entity.async_set_hvac_mode(HVACMode.OFF)


def test_number_helper():
    """Test number parsing falls back for bad values."""
    assert _number("21.0", None) == 21.0
    assert _number("junk", 5.0) == 5.0
    assert _number(None, None) is None


def test_temperature_item_helper():
    """Test temperature item extraction guards malformed payloads."""
    assert _temperature_item({}) == {}
    assert _temperature_item({PATH_TEMPERATURES: {FIELD_ITEMS: []}}) == {}
    assert _temperature_item({PATH_TEMPERATURES: {FIELD_ITEMS: ["junk"]}}) == {}


def test_quantize_helper():
    """Test temperature quantization within range."""
    assert _quantize(22.4, 16.0, 30.0, 1.0) == 22.0
    assert _quantize(22.6, 16.0, 30.0, 0.5) == 22.5
    assert _quantize(10.0, 16.0, 30.0, 1.0) == 16.0
    assert _quantize(35.0, 16.0, 30.0, 1.0) == 30.0
    assert _quantize(22.0, 16.0, 30.0, 0.0) == 22.0  # zero step -> default
