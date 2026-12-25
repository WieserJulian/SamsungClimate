"""Climate entity for Samsung AC Local."""

import logging
from typing import Any

from homeassistant.components.climate import ClimateEntity, HVACMode
from homeassistant.const import UnitOfTemperature

from .api import SamsungACClient
from .const import DOMAIN, URI_PROPERTY

_LOGGER = logging.getLogger(__name__)

SUPPORTED_MODES = [
    HVACMode.OFF,
    HVACMode.AUTO,
    HVACMode.COOL,
    HVACMode.DRY,
    HVACMode.FAN_ONLY,
    HVACMode.HEAT,
]


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    """Set up climate entities."""
    client = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([SamsungACClimate(client, entry.entry_id, entry.title)])


class SamsungACClimate(ClimateEntity):
    """Samsung AC Climate entity."""

    _attr_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_hvac_modes = SUPPORTED_MODES

    def __init__(self, client: SamsungACClient, entry_id: str, name: str) -> None:
        """Initialize the entity."""
        self._client = client
        self._attr_name = name
        self._attr_unique_id = f"{entry_id}-climate"
        self._hvac_mode = HVACMode.OFF
        self._target_temperature = 24.0

    @property
    def hvac_mode(self) -> HVACMode:
        """Return the current HVAC mode."""
        return self._hvac_mode

    @property
    def target_temperature(self) -> float:
        """Return the target temperature."""
        return self._target_temperature

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        """Set HVAC mode."""
        try:
            payload = f'{{"hvac_mode": "{hvac_mode}"}}'.encode("utf-8")
            await self._client.put_resource(f"{URI_PROPERTY}/hvac_mode", payload)
            self._hvac_mode = hvac_mode
            _LOGGER.info("Successfully set HVAC mode to %s", hvac_mode)
        except Exception as e:
            _LOGGER.error("Failed to set HVAC mode to %s: %s", hvac_mode, e)

    async def async_set_temperature(self, **kwargs: Any) -> None:
        """Set temperature."""
        if "temperature" in kwargs:
            try:
                new_temp = kwargs["temperature"]
                payload = f'{{"target_temperature": {new_temp}}}'.encode("utf-8")
                await self._client.put_resource(f"{URI_PROPERTY}/target_temperature", payload)
                self._target_temperature = new_temp
                _LOGGER.info("Successfully set target temperature to %s", new_temp)
            except Exception as e:
                _LOGGER.error("Failed to set temperature to %s: %s", kwargs["temperature"], e)

    async def async_update(self) -> None:
        """Update state from the device."""
        try:
            # Fetch the current state from the device properties
            response = await self._client.get_resource(URI_PROPERTY)
            _LOGGER.debug("Received update from device: %s", response)
            # Update the entity state from the response
            if "target_temperature" in response:
                try:
                    self._target_temperature = float(response["target_temperature"])
                except (TypeError, ValueError):
                    pass
            if "hvac_mode" in response:
                self._hvac_mode = response["hvac_mode"]
        except Exception as e:
            _LOGGER.error("Failed to update device state: %s", e)
            # We don't want to crash the whole update cycle if one property fails
            pass
