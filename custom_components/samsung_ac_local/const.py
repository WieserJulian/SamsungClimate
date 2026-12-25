"""Constants for Samsung AC Local integration."""

DOMAIN = "samsung_ac_local"

# Supported HVAC Modes
MODE_OFF = "off"
MODE_AUTO = "auto"
MODE_COOL = "cool"
MODE_DRY = "dry"
MODE_FAN = "fan_only"
MODE_HEAT = "heat"

# Command paths (Resource URIs)
# These are typical for OCF, but might need adjustment based on discovery
URI_DEVICE = "/oic/d"
URI_RESOURCES = "/oic/res"
URI_ACL = "/oic/sec/acl"
URI_PROPERTY = "/device/0/properties" # Example pattern
