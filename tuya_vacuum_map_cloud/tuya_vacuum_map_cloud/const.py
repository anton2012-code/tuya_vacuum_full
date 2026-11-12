"""Constants for the Tuya Vacuum Map (Cloud) integration."""

DOMAIN = "tuya_vacuum_map_cloud"

CONF_CLIENT_ID = "client_id"
CONF_CLIENT_SECRET = "client_secret"
CONF_REGION = "region"
CONF_DEVICE_ID = "device_id"
CONF_MAP_SCALE = "map_scale"

# Data Center hosts (must match the project's Data Center at iot.tuya.com).
REGIONS = {
    "cn": "openapi.tuyacn.com",
    "us": "openapi.tuyaus.com",
    "us-e": "openapi-ueaz.tuyaus.com",
    "eu": "openapi.tuyaeu.com",
    "eu-w": "openapi-weaz.tuyaeu.com",
    "in": "openapi.tuyain.com",
    "sg": "openapi-sg.iotbing.com",
}
DEFAULT_REGION = "eu"

DEFAULT_MAP_SCALE = 5
DEFAULT_SCAN_INTERVAL = 600  # seconds between cloud checks for a new map

LIST_PATH = "/v1.0/users/sweepers/file/{device_id}/list"
DOWNLOAD_PATH = "/v1.0/users/sweepers/file/{device_id}/download"
FILE_TYPES = ("collect_recode", "pic")