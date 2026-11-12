"""Map editor: draw/erase walls, rename/merge rooms on the latest PNG.

The edited image is saved as ``<record_id>_edited.png`` plus a JSON
sidecar.  ``map_editor`` also exposes the pieces used by the
``tuya_vacuum_full.edit_map`` service to re-encode the map with the
LZ4 tolerant encoder (see ``api.encode_map``).
"""

from __future__ import annotations

import io
import json
import logging
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

_LOGGER = logging.getLogger(__name__)

WALL = (255, 255, 255)     # wall pixels
FLOOR = (44, 50, 64)       # background
UNKNOWN = (120, 120, 120)


def _load(png_bytes: bytes) -> Image.Image:
    return Image.open(io.BytesIO(png_bytes)).convert("RGB")


def _save(image: Image.Image, output_dir: str, record_id: int) -> str:
    path = Path(output_dir) / f"{record_id}_edited.png"
    image.save(path, format="PNG")
    return str(path)


def edit_map_image(
    png_bytes: bytes,
    width: int,
    height: int,
    *,
    walls: list[list[int]] | None = None,
    erase: list[list[int]] | None = None,
    rename_room: list[list[Any]] | None = None,
    merge_rooms: list[int] | None = None,
    record_id: int = 0,
    rooms: list[dict] | None = None,
    output_dir: str = ".",
) -> dict[str, Any]:
    """Apply edits to a rendered map PNG.

    walls / erase: lists of [x, y] points (pixel coords on the scaled
    image; they are divided by the scale factor when mapping back).
    rename_room: [[room_id, new_name], ...]
    merge_rooms: [room_id_a, room_id_b, ...] -> merged into the first.

    Returns {"edited_png": str, "rooms": [...], "error": str|None}
    """
    result: dict[str, Any] = {"edited_png": "", "rooms": [], "error": None}
    try:
        image = _load(png_bytes)
    except Exception as err:  # noqa: BLE001
        result["error"] = f"Cannot open PNG: {err}"
        return result

    draw = ImageDraw.Draw(image)
    # Determine the scale factor used when rendering (PNG is width*scale).
    scale = max(1, image.width // max(1, width))

    for point in walls or []:
        x, y = int(point[0] / scale), int(point[1] / scale)
        if 0 <= x < width and 0 <= y < height:
            px, py = x * scale, y * scale
            for dx in range(scale):
                for dy in range(scale):
                    draw.point((px + dx, py + dy), fill=WALL)

    for point in erase or []:
        x, y = int(point[0] / scale), int(point[1] / scale)
        if 0 <= x < width and 0 <= y < height:
            px, py = x * scale, y * scale
            for dx in range(scale):
                for dy in range(scale):
                    draw.point((px + dx, py + dy), fill=FLOOR)

    room_list = list(rooms or [])
    # Rename rooms.
    for entry in rename_room or []:
        rid, name = int(entry[0]), str(entry[1])
        for room in room_list:
            if int(room.get("id", -1)) == rid:
                room["name"] = name
    # Merge rooms: keep the first id, drop the others.
    if merge_rooms:
        keep = int(merge_rooms[0])
        drop = {int(r) for r in merge_rooms[1:]}
        room_list = [r for r in room_list if int(r.get("id", -1)) not in drop]
        for room in room_list:
            if int(room.get("id", -1)) == keep:
                room["name"] = room.get("name", f"Room {keep}") + " (merged)"

    edited_png = _save(image, output_dir, record_id or 0)
    sidecar = Path(output_dir) / f"{record_id or 0}_edited.json"
    sidecar.write_text(
        json.dumps({"rooms": room_list}, ensure_ascii=False, indent=2),
        encoding="utf-8")
    result["edited_png"] = edited_png
    result["rooms"] = room_list
    _LOGGER.info("Map edited: %s (rooms: %s)", edited_png,
                 [r.get("name") for r in room_list])
    return result
