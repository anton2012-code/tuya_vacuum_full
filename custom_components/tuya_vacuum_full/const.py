"""Constants for the Tuya Vacuum (Full) integration."""

DOMAIN = "tuya_vacuum_full"

# Configuration keys (used by config_flow)
CONF_CLIENT_ID = "client_id"
CONF_CLIENT_SECRET = "client_secret"
CONF_REGION = "region"
CONF_DEVICE_ID = "device_id"
CONF_MAP_SCALE = "map_scale"
CONF_TRACK_POSITION = "track_position"
# App login code from the SmartLife/Tuya app (needed for the user-scoped
# token that the map endpoints require).
CONF_APP_CODE = "app_code"

REGIONS = ["eu", "us", "cn", "in"]

# Platform domains handled by this integration. NOTE: the file for "sensor"
# must be named sensor.py, so position entities are exposed from there.
PLATFORMS = ["camera", "binary_sensor", "sensor"]
