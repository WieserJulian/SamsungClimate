"""Climate entity for Samsung AC Local."""

import logging
from datetime import timedelta
from typing import Any

from homeassistant.components.climate import ClimateEntity
from homeassistant.const import (
    CONF_TEMPERATURE,
    STATE_OFF,
    DEVICE_CLASS_AC,
    TEMPERATURE_UNIT_CELSIUS,
)
from homeassistant.helpers import restore_state

from .const import DOMAIN, MODE_OFF, MODE_COOL, MODE_HEAT, MODE_AUTO, MODE_DRY, MODE_FAN, URI_PROPERTY
from .api import SamsungACClient

_LOGGER = logging.getLogger(__name__)

async def async_setup_entry(hass, entry, async_add_entities):
    """Set up climate entities."""
    client = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([SamsungACClimate(client, entry.title)])

class SamsungACClimate(ClimateEntity):
    """Samsung AC Climate entity."""

    def __init__(self, client: SamsungACClient, name: str):
        self._client = client
        self._name = name
        self._state = STATE_OFF
        self._target_temperature = 24.0
        self._hvac_mode = MODE_OFF
        self._temperature_unit = TEMPERATURE_UNIT_CELSIUS

    @property
    def name(self) -> str:
        return self._name

    @property
    def hvac_mode(self) -> str:
        return self._hvac_mode

    @hvac_mode.setter
    def hvac_mode(self, mode: str) -> None:
        self._hvac_mode = mode

    @property
    def target_temperature(self) -> float:
        return self._target_temperature

    @target_temperature.setter
    def target_temperature(self, temperature: float) -> None:
        self._target_temperature = temperature

    @property
    def temperature_unit(self) -> str:
        return self._temperature_unit

    @property
    def device_class(self) -> str:
        return DEVICE_CLASS_AC

    @property
    def is_available(self) -> bool:
        return True

    async def async_set_hvac_mode(self, hvac_mode: str) -> None:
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
