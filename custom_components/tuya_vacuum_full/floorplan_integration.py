"""External floor-plan binding.

Reads ``floorplan.json`` (scale, offset, optional image) and transforms
the vacuum's bitmap coordinates into the floor-plan coordinate system.

Example ``floorplan.json``::

    {
      "name": "Neonplan 3D",
      "scale": 0.02,            # metres per floor-plan pixel
      "offset": {"x": 0.0, "y": 0.0},   # metres
      "image": "floorplan.png", # optional background image
      "rotation_deg": 0.0
    }
"""

from __future__ import annotations

import json
import logging
import math
from pathlib import Path
from typing import Any

_LOGGER = logging.getLogger(__name__)


class FloorPlan:
    """A parsed floor-plan definition."""

    def __init__(self, data: dict[str, Any], base_dir: str | Path) -> None:
        self.name = str(data.get("name", "floorplan"))
        self.scale = float(data.get("scale", 0.05))     # m per fp pixel
        self.offset_x = float(data.get("offset", {}).get("x", 0.0))
        self.offset_y = float(data.get("offset", {}).get("y", 0.0))
        self.rotation_deg = float(data.get("rotation_deg", 0.0))
        self.image = data.get("image")
        self.base_dir = Path(base_dir)

    @classmethod
    def load(cls, path: str | Path) -> "FloorPlan":
        path = Path(path)
        data = json.loads(path.read_text(encoding="utf-8"))
        return cls(data, path.parent)

    @property
    def image_path(self) -> Path | None:
        if self.image:
            return self.base_dir / self.image
        return None

    def vacuum_to_floorplan(self, x: float, y: float) -> tuple[float, float]:
        """Convert vacuum map coordinates (cells) to floor-plan metres."""
        # vacuum cells -> metres (5 cm per cell is the usual Tuya scale)
        metres_x = x * 0.05
        metres_y = y * 0.05
        rad = math.radians(self.rotation_deg)
        cos_r, sin_r = math.cos(rad), math.sin(rad)
        rot_x = metres_x * cos_r - metres_y * sin_r
        rot_y = metres_x * sin_r + metres_y * cos_r
        return rot_x + self.offset_x, rot_y + self.offset_y

    def floorplan_to_vacuum(self, mx: float, my: float) -> tuple[float, float]:
        """Inverse of vacuum_to_floorplan (metres -> vacuum cells)."""
        dx = mx - self.offset_x
        dy = my - self.offset_y
        rad = math.radians(-self.rotation_deg)
        cos_r, sin_r = math.cos(rad), math.sin(rad)
        metres_x = dx * cos_r - dy * sin_r
        metres_y = dx * sin_r + dy * cos_r
        return metres_x / 0.05, metres_y / 0.05

    def position_px(self, x: float, y: float, image_width: int) -> tuple[float, float]:
        """Convert vacuum coordinates to floor-plan image pixel coords."""
        mx, my = self.vacuum_to_floorplan(x, y)
        return mx / self.scale, my / self.scale


def load_floorplan(hass_config_path: str,
                   filename: str = "floorplan.json") -> FloorPlan:
    """Load ``floorplan.json`` from the HA config directory."""
    path = Path(hass_config_path) / filename
    if not path.is_file():
        _LOGGER.warning("Floor-plan file not found: %s", path)
        raise FileNotFoundError(str(path))
    return FloorPlan.load(path)
