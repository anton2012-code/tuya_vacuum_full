"""Constants for the Tuya Vacuum (Full) integration."""

from __future__ import annotations

from datetime import timedelta

DOMAIN = "tuya_vacuum_full"
NAME = "Tuya Vacuum (Full)"
MANUFACTURER = "Tuvio"
MODEL = "TR04MLBB"

# --- Config entry keys ------------------------------------------------------
CONF_CLIENT_ID = "client_id"
CONF_CLIENT_SECRET = "client_secret"
CONF_REGION = "region"
CONF_DEVICE_ID = "device_id"
CONF_MAP_SCALE = "map_scale"
CONF_TRACK_POSITION = "track_position"
CONF_FLOORPLAN = "floorplan"

# --- Defaults ----------------------------------------------------------------
DEFAULT_REGION = "eu"
DEFAULT_MAP_SCALE = 5          # pixels per map cell
DEFAULT_SCAN_INTERVAL = 60     # seconds between archive checks
POSITION_SCAN_INTERVAL = timedelta(seconds=10)  # /status polling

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

# --- Tuya OpenAPI endpoints --------------------------------------------------
API_LIST = "/v1.0/users/sweepers/file/{device_id}/list"
API_DOWNLOAD = "/v1.0/users/sweepers/file/{device_id}/download"
API_COMMANDS = "/v1.0/devices/{device_id}/commands"
API_STATUS = "/v1.0/devices/{device_id}/status"
FILE_TYPE_HISTORY = "collect_recode"

# --- Services ----------------------------------------------------------------
SERVICE_START_CLEAN = "start_clean"
SERVICE_STOP_CLEAN = "stop_clean"
SERVICE_PAUSE_CLEAN = "pause_clean"
SERVICE_RESUME_CLEAN = "resume_clean"
SERVICE_LOCATE = "locate"
SERVICE_UPLOAD_MAP = "upload_map"
SERVICE_EDIT_MAP = "edit_map"

# --- Service call attributes --------------------------------------------------
ATTR_ROOM_IDS = "room_ids"
ATTR_FILE_PATH = "file_path"
ATTR_UPLOAD_TO_CLOUD = "upload_to_cloud"
ATTR_WALLS = "walls"
ATTR_ERASE = "erase"
ATTR_RENAME_ROOM = "rename_room"
ATTR_MERGE_ROOMS = "merge_rooms"
ATTR_INTERACTIVE = "interactive"

# --- Status attributes --------------------------------------------------------
ATTR_X = "x"
ATTR_Y = "y"
ATTR_HEADING = "heading"

# --- Device status DP codes (Tuvio TR04MLBB) ---------------------------------
DP_CODE_POSITION_X = "position_x"
DP_CODE_POSITION_Y = "position_y"
DP_CODE_HEADING = "heading"
DP_CODE_ROBOT_POSITION = "robot_position"

# --- Map archive limits --------------------------------------------------------
MAX_HISTORY_CAMERAS = 12
