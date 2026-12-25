"""Constants for the Samsung AC Local integration."""

from homeassistant.components.climate import HVACMode

DOMAIN = "samsung_ac_local"

CONF_HOST = "host"
CONF_PORT = "port"
CONF_CERT_PATH = "cert_path"
CONF_KEY_PATH = "key_path"

# Samsung ACs answer CoAP-over-DTLS on 49154; older firmware used 49153/49155.
DEFAULT_PORT = 49154
FALLBACK_PORTS = (49155, 49153)
CONNECT_TIMEOUT = 10.0
REQUEST_TIMEOUT = 8.0
UPDATE_INTERVAL_SECONDS = 30

# OCF multicast discovery (plaintext CoAP) used to auto-detect the AC.
DISCOVERY_GROUP = "224.0.1.187"
DISCOVERY_PORT = 5683
DISCOVERY_TIMEOUT = 3.0
AC_RESOURCE_TYPE = "oic.d.airconditioner"

# CoAP codes treated as success: 2.04 Changed (writes) and 2.05 Content (reads).
SUCCESS_CODES = (68, 69)

# Resource paths of the Samsung vendor data model (prefix "x.com.samsung.da.").
PATH_DEVICE = "/oic/d"
PATH_DIRECTORY = "/oic/res"
PATH_POWER = "/power/vs/0"
PATH_MODE = "/mode/vs/0"
PATH_PRESET = "/mode/convenient/vs/0"
PATH_TEMPERATURES = "/temperatures/vs/0"
PATH_WIND_STRENGTH = "/wind/strength/vs/0"
PATH_WIND_DIRECTION = "/wind/direction/vs/0"

# Resources polled on every coordinator update.
POLL_PATHS = (
    PATH_POWER,
    PATH_MODE,
    PATH_PRESET,
    PATH_TEMPERATURES,
    PATH_WIND_STRENGTH,
    PATH_WIND_DIRECTION,
)

FIELD_POWER = "x.com.samsung.da.power"
FIELD_MODES = "x.com.samsung.da.modes"
FIELD_SUPPORTED_MODES = "x.com.samsung.da.supportedModes"
FIELD_ITEMS = "x.com.samsung.da.items"
FIELD_ITEM_ID = "x.com.samsung.da.id"
FIELD_CURRENT = "x.com.samsung.da.current"
FIELD_DESIRED = "x.com.samsung.da.desired"
FIELD_MINIMUM = "x.com.samsung.da.minimum"
FIELD_MAXIMUM = "x.com.samsung.da.maximum"
FIELD_INCREMENT = "x.com.samsung.da.increment"
FIELD_WORKING_MODE = "workingMode"

# Samsung working mode <-> HA HVAC mode. OFF is driven by the power resource,
# not by the mode resource.
DEVICE_TO_HVAC = {
    "Auto": HVACMode.AUTO,
    "Cool": HVACMode.COOL,
    "Dry": HVACMode.DRY,
    "Fan": HVACMode.FAN_ONLY,
    "Heat": HVACMode.HEAT,
}
HVAC_TO_DEVICE = {hvac: mode for mode, hvac in DEVICE_TO_HVAC.items()}

# Fan speed codes reported by /wind/strength/vs/0.
FAN_CODES = {"0": "auto", "1": "low", "2": "medium", "3": "high", "4": "turbo"}
FAN_CODE_FOR_MODE = {fan: code for code, fan in FAN_CODES.items()}

# Swing codes reported by /wind/direction/vs/0.
SWING_CODES = {
    "Fix": "off",
    "All": "both",
    "Up_And_Low": "vertical",
    "Left_And_Right": "horizontal",
}
SWING_CODE_FOR_MODE = {swing: code for code, swing in SWING_CODES.items()}

# Preset (convenient) modes: "Off" on the device means no preset is active.
PRESET_OFF = "Off"
