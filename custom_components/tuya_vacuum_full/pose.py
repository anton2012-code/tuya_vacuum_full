"""Decode the pose/geometry carried in the `command_trans` DP.

Frame layout observed on Tuvio TR04MLBB (verified from a live dump):

    aa 00 <seq> 1b 02 <count:u16be> <count x (x:i16be, y:i16be)> ... <checksum>

  * aa    - header (aa = geometry/pose frame)
  * 00    - protocol version
  * seq   - sequence number, changes per frame
  * 1b    - command id
  * 02 0004 - descriptor: type 2, four points -> a rectangle
  * points  - (x, y) pairs in millimetres, signed big-endian int16
  * last  - checksum = sum(payload) & 0xFF, where payload = bytes[3:-1]

Example (docked):
    aa 00 26 1b 02 00 04 f9f2 ff6a fbfa ff6a fbfa fd30 f9f2 fd30 ...
    descriptor type 2 gives rectangle (-1550,-150)..(-1030,-720) -> dock area
"""
from __future__ import annotations

import base64
import struct
from typing import Any

HEADER = 0xAA


class FrameError(ValueError):
    """Malformed command_trans payload."""


def checksum(raw: bytes) -> int:
    """Tuya vacuum frame checksum: sum of payload bytes (after cmd) mod 256."""
    return sum(raw[3:-1]) & 0xFF


def verify(raw: bytes) -> bool:
    return bool(raw) and checksum(raw) == raw[-1]


def parse_pose(b64: str) -> dict[str, Any] | None:
    """Parse a command_trans DP value into geometry + current pose.

    Returns None when the payload is not a geometry frame (e.g. empty, or a
    single-point instruction). Never raises for unknown-but-well-formed input.
    """
    if not b64:
        return None
    try:
        raw = base64.b64decode(b64, validate=False)
    except Exception:  # noqa: BLE001
        return None
    if len(raw) < 6 or raw[0] != HEADER:
        return None
    if not verify(raw):
        return None

    payload = raw[4:-1]
    points: list[tuple[int, int]] = []
    i = 0
    rects = 0
    while i + 3 <= len(payload):
        _kind = payload[i]
        count = struct.unpack(">H", payload[i + 1:i + 3])[0]
        i += 3
        if count > 64 or i + count * 4 > len(payload):
            break
        for _ in range(count):
            x, y = struct.unpack(">hh", payload[i:i + 4])
            points.append((x, y))
            i += 4
        rects += 1

    if not points:
        return None

    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    return {
        "seq": raw[2],
        "cmd": raw[3],
        "points": points,
        "rects": rects,
        "center": {"x": (min(xs) + max(xs)) / 2, "y": (min(ys) + max(ys)) / 2},
        "bbox": {"x0": min(xs), "y0": min(ys), "x1": max(xs), "y1": max(ys)},
        "raw_hex": raw.hex(" "),
    }
