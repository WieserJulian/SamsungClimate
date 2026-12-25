"""Climate platform for Samsung AC Local."""

from __future__ import annotations

import asyncio
import logging
from datetime import timedelta
from typing import Any

from homeassistant.components.climate import (
    ATTR_TEMPERATURE,
    PRESET_NONE,
    ClimateEntity,
    ClimateEntityFeature,
    HVACMode,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfTemperature
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import SamsungACClient, SamsungACError
from .const import (
    DEVICE_TO_HVAC,
    DOMAIN,
    FAN_CODE_FOR_MODE,
    FAN_CODES,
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
    HVAC_TO_DEVICE,
    PATH_MODE,
    PATH_POWER,
    PATH_PRESET,
    PATH_TEMPERATURES,
    PATH_WIND_DIRECTION,
    PATH_WIND_STRENGTH,
    POLL_PATHS,
    PRESET_OFF,
    SWING_CODE_FOR_MODE,
    SWING_CODES,
    UPDATE_INTERVAL_SECONDS,
)

_LOGGER = logging.getLogger(__name__)

DEFAULT_MIN_TEMP = 16.0
DEFAULT_MAX_TEMP = 30.0
DEFAULT_STEP = 1.0


class SamsungACCoordinator(DataUpdateCoordinator[dict[str, dict]]):
    """Poll the AC's OCF resources and keep the latest payloads."""

    def __init__(self, hass: HomeAssistant, client: SamsungACClient) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=timedelta(seconds=UPDATE_INTERVAL_SECONDS),
        )
        self.client = client

    async def _async_update_data(self) -> dict[str, dict]:
        """Read all resources, keeping last known values for failures."""
        results = await asyncio.gather(
            *(self.client.get_resource(path) for path in POLL_PATHS),
            return_exceptions=True,
        )
        data: dict[str, dict] = {}
        previous = self.data or {}
        for path, result in zip(POLL_PATHS, results, strict=True):
            if isinstance(result, BaseException):
                _LOGGER.warning("Could not read %s from the AC: %s", path, result)
                if path in previous:
                    data[path] = previous[path]
            else:
                data[path] = result
        if not data:
            raise UpdateFailed("no AC resources could be read")
        return data


def _resource(data: dict[str, dict], path: str) -> dict:
    """Return the payload for a resource path, or an empty dict."""
    resource = data.get(path)
    return resource if isinstance(resource, dict) else {}


def _temperature_item(data: dict[str, dict]) -> dict:
    """Return the first temperature item, or an empty dict."""
    items = _resource(data, PATH_TEMPERATURES).get(FIELD_ITEMS) or []
    if items and isinstance(items[0], dict):
        return items[0]
    return {}


def _number(value: Any, default: float | None) -> float | None:
    """Parse a device number (they report strings), with a fallback."""
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _quantize(value: float, minimum: float, maximum: float, step: float) -> float:
    """Snap a temperature to the device increment within its range."""
    step = step if step > 0 else DEFAULT_STEP
    steps = round((value - minimum) / step)
    return min(max(minimum + steps * step, minimum), maximum)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities
) -> None:
    """Set up the Samsung AC climate entity."""
    client: SamsungACClient = hass.data[DOMAIN][entry.entry_id]
    coordinator = SamsungACCoordinator(hass, client)
    await coordinator.async_config_entry_first_refresh()
    async_add_entities([SamsungACClimate(coordinator, client, entry)])


class SamsungACClimate(ClimateEntity):
    """Climate entity for a Samsung air conditioner."""

    _attr_name = None  # named after its device
    _attr_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_supported_features = (
        ClimateEntityFeature.TARGET_TEMPERATURE
        | ClimateEntityFeature.FAN_MODE
        | ClimateEntityFeature.SWING_MODE
        | ClimateEntityFeature.PRESET_MODE
        | ClimateEntityFeature.TURN_ON
        | ClimateEntityFeature.TURN_OFF
    )
    _attr_hvac_modes = [HVACMode.OFF, *DEVICE_TO_HVAC.values()]
    _attr_fan_modes = list(FAN_CODES.values())
    _attr_swing_modes = list(SWING_CODES.values())
    _attr_preset_modes = [PRESET_NONE]

    def __init__(
        self,
        coordinator: SamsungACCoordinator,
        client: SamsungACClient,
        entry: ConfigEntry,
    ) -> None:
        """Initialize the climate entity."""
        super().__init__()
        self.coordinator = coordinator
        self.client = client
        self._attr_unique_id = f"{entry.entry_id}-climate"

    @property
    def device_info(self) -> dict[str, Any] | None:
        """Return the device registry info captured at connect time."""
        return self.client.device_info or None

    @property
    def _resources(self) -> dict[str, dict]:
        """Current resource payloads from the coordinator."""
        return self.coordinator.data or {}

    @property
    def available(self) -> bool:
        """True while the coordinator can read the device."""
        return self.coordinator.last_update_success

    @property
    def hvac_mode(self) -> HVACMode:
        """Return the current HVAC mode; OFF is driven by the power resource."""
        if _resource(self._resources, PATH_POWER).get(FIELD_POWER) == "Off":
            return HVACMode.OFF
        working_mode = _resource(self._resources, PATH_MODE).get(FIELD_WORKING_MODE)
        hvac_mode = DEVICE_TO_HVAC.get(working_mode)
        if hvac_mode in self.hvac_modes:
            return hvac_mode
        return HVACMode.AUTO

    @property
    def preset_mode(self) -> str | None:
        """Return the current preset (convenient) mode."""
        mode = _resource(self._resources, PATH_PRESET).get(FIELD_MODES)
        if not mode or mode == PRESET_OFF:
            return PRESET_NONE
        return mode.lower()

    @property
    def fan_mode(self) -> str | None:
        """Return the current fan mode."""
        code = _resource(self._resources, PATH_WIND_STRENGTH).get(FIELD_MODES)
        return FAN_CODES.get(code)

    @property
    def swing_mode(self) -> str | None:
        """Return the current swing mode."""
        code = _resource(self._resources, PATH_WIND_DIRECTION).get(FIELD_MODES)
        return SWING_CODES.get(code)

    @property
    def current_temperature(self) -> float | None:
        """Return the room temperature reported by the AC."""
        return _number(_temperature_item(self._resources).get(FIELD_CURRENT), None)

    @property
    def target_temperature(self) -> float | None:
        """Return the target temperature set on the AC."""
        return _number(_temperature_item(self._resources).get(FIELD_DESIRED), None)

    @property
    def min_temp(self) -> float:
        """Return the lowest temperature the AC accepts."""
        item = _temperature_item(self._resources)
        return _number(item.get(FIELD_MINIMUM), DEFAULT_MIN_TEMP)

    @property
    def max_temp(self) -> float:
        """Return the highest temperature the AC accepts."""
        item = _temperature_item(self._resources)
        return _number(item.get(FIELD_MAXIMUM), DEFAULT_MAX_TEMP)

    @property
    def target_temperature_step(self) -> float:
        """Return the temperature increment the AC accepts."""
        item = _temperature_item(self._resources)
        return _number(item.get(FIELD_INCREMENT), DEFAULT_STEP)

    async def async_added_to_hass(self) -> None:
        """Register the coordinator listener when added to hass."""
        await super().async_added_to_hass()
        self.async_on_remove(
            self.coordinator.async_add_listener(self._handle_coordinator_update)
        )
        self._update_options()

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        self._update_options()
        self.async_write_ha_state()

    @callback
    def _update_options(self) -> None:
        """Rebuild the mode lists from the device's supportedModes."""
        supported = _resource(self._resources, PATH_MODE).get(FIELD_SUPPORTED_MODES) or []
        hvac_modes = [
            HVACMode.OFF,
            *[DEVICE_TO_HVAC[mode] for mode in supported if mode in DEVICE_TO_HVAC],
        ]
        if len(hvac_modes) > 1:
            self._attr_hvac_modes = hvac_modes

        supported = (
            _resource(self._resources, PATH_PRESET).get(FIELD_SUPPORTED_MODES) or []
        )
        preset_modes = [
            PRESET_NONE,
            *[mode.lower() for mode in supported if mode != PRESET_OFF],
        ]
        if len(preset_modes) > 1:
            self._attr_preset_modes = preset_modes

        supported = (
            _resource(self._resources, PATH_WIND_STRENGTH).get(FIELD_SUPPORTED_MODES)
            or []
        )
        fan_modes = [FAN_CODES[code] for code in supported if code in FAN_CODES]
        if fan_modes:
            self._attr_fan_modes = fan_modes

        supported = (
            _resource(self._resources, PATH_WIND_DIRECTION).get(FIELD_SUPPORTED_MODES)
            or []
        )
        swing_modes = [SWING_CODES[code] for code in supported if code in SWING_CODES]
        if swing_modes:
            self._attr_swing_modes = swing_modes

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        """Set the HVAC mode; turning on/off writes the power resource."""
        if hvac_mode is HVACMode.OFF:
            await self._set(PATH_POWER, {FIELD_POWER: "Off"}, "power")
        else:
            if self.hvac_mode is HVACMode.OFF:
                await self._set(PATH_POWER, {FIELD_POWER: "On"}, "power")
            device_mode = HVAC_TO_DEVICE.get(hvac_mode)
            if device_mode is not None:
                await self._set(PATH_MODE, {FIELD_MODES: [device_mode]}, "mode")
        await self.coordinator.async_request_refresh()

    async def async_turn_on(self) -> None:
        """Turn the AC on."""
        await self._set(PATH_POWER, {FIELD_POWER: "On"}, "power")
        await self.coordinator.async_request_refresh()

    async def async_turn_off(self) -> None:
        """Turn the AC off."""
        await self._set(PATH_POWER, {FIELD_POWER: "Off"}, "power")
        await self.coordinator.async_request_refresh()

    async def async_set_temperature(self, **kwargs: Any) -> None:
        """Set the target temperature, quantized to the device increment."""
        temperature = _number(kwargs.get(ATTR_TEMPERATURE), None)
        if temperature is None:
            return
        item = _temperature_item(self._resources)
        minimum = _number(item.get(FIELD_MINIMUM), DEFAULT_MIN_TEMP)
        maximum = _number(item.get(FIELD_MAXIMUM), DEFAULT_MAX_TEMP)
        step = _number(item.get(FIELD_INCREMENT), DEFAULT_STEP)
        target = _quantize(temperature, minimum, maximum, step)
        body = {FIELD_ITEMS: [{FIELD_ITEM_ID: "0", FIELD_DESIRED: f"{target:g}"}]}
        await self._set(PATH_TEMPERATURES, body, "temperature")
        await self.coordinator.async_request_refresh()

    async def async_set_fan_mode(self, fan_mode: str) -> None:
        """Set the fan mode."""
        await self._set(
            PATH_WIND_STRENGTH, {FIELD_MODES: FAN_CODE_FOR_MODE[fan_mode]}, "fan mode"
        )
        await self.coordinator.async_request_refresh()

    async def async_set_swing_mode(self, swing_mode: str) -> None:
        """Set the swing mode."""
        await self._set(
            PATH_WIND_DIRECTION, {FIELD_MODES: SWING_CODE_FOR_MODE[swing_mode]}, "swing"
        )
        await self.coordinator.async_request_refresh()

    async def async_set_preset_mode(self, preset_mode: str | None) -> None:
        """Set the preset (convenient) mode."""
        if not preset_mode or preset_mode == PRESET_NONE:
            value = PRESET_OFF
        else:
            value = preset_mode.capitalize()
        await self._set(PATH_PRESET, {FIELD_MODES: value}, "preset mode")
        await self.coordinator.async_request_refresh()

    async def _set(self, path: str, body: dict, description: str) -> None:
        """Write to a resource, converting client errors for the UI."""
        try:
            await self.client.set_resource(path, body)
        except SamsungACError as err:
            raise HomeAssistantError(f"Could not set {description}: {err}") from err
