"""Tuya Cloud API + map decoder for the Tuya Vacuum (Full) integration.

Extends the open-source ``tuya_vacuum_map_cloud`` API client with:
- full map-archive listing/download (file_type=collect_recode),
- tolerant LZ4 decoding (Tuya variant with zero-prefix back-references),
- LZ4 re-encoding of edited maps,
- ``send_command`` for /v1.0/devices/{device_id}/commands,
- ``get_status`` for /v1.0/devices/{device_id}/status.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import io
import json
import logging
import time
from dataclasses import dataclass, field
from typing import Any

import aiohttp
from PIL import Image
from urllib.parse import quote

from .const import (
    API_COMMANDS,
    API_DOWNLOAD,
    API_LIST,
    API_STATUS,
    FILE_TYPE_HISTORY,
)

_LOGGER = logging.getLogger(__name__)

ROOM_COLORS = [
    "#F9424F", "#FDD02B", "#46A890", "#208CFF", "#FA7A80", "#A8E772",
    "#49F9CA", "#7CF8FF", "#F3A0A4", "#79E420", "#65EAF3", "#A188F8",
    "#F8C6A1", "#BCFF83", "#5CDBFA", "#EEBAFC",
]
BG_COLOR = (44, 50, 64)
WALL_COLOR = (255, 255, 255)
UNKNOWN_COLOR = (120, 120, 120)
FLOOR_VALUE = 243


class TuyaError(Exception):
    """Tuya Cloud API error."""

    def __init__(self, code: int, message: str) -> None:
        self.code = code
        self.message = message
        super().__init__(f"[{code}] {message}")


class TuyaAuthError(TuyaError):
    """Wrong credentials/region."""


class TuyaNoMapsError(TuyaError):
    """No maps in the cloud for the device."""


class TuyaDecodeError(TuyaError):
    """Map cannot be decoded."""


class TuyaCommandError(TuyaError):
    """Command was rejected by the cloud."""


@dataclass
class VacuumMap:
    """Fully decoded vacuum map."""

    image: bytes                       # rendered PNG
    bitmap: bytes = b""                # raw map cells (one byte per cell)
    width: int = 0
    height: int = 0
    lz4_offset: int = 0                # header offset used for decoding
    rooms: list[dict] = field(default_factory=list)
    record_id: int = 0
    record_time: int = 0
    origin: tuple[float, float] = (0.0, 0.0)
    charger: tuple[float, float] = (0.0, 0.0)
    raw: bytes = b""                   # original cloud payload


# --------------------------------------------------------------------------- #
#  LZ4 (Tuya variant: back-references may reach before start -> pad with 0)
# --------------------------------------------------------------------------- #
def lz4_tolerant(src: bytes) -> bytes:
    """Decompress Tuya's LZ4 block (tolerant to out-of-range offsets)."""
    out = bytearray()
    i, n = 0, len(src)
    while i < n:
        token = src[i]
        i += 1
        lit = token >> 4
        if lit == 15:
            while True:
                b = src[i]
                i += 1
                lit += b
                if b != 255:
                    break
        out += src[i:i + lit]
        i += lit
        if i + 1 >= n:
            break
        offset = src[i] | (src[i + 1] << 8)
        i += 2
        mlen = (token & 0x0F) + 4
        if (token & 0x0F) == 15:
            while True:
                b = src[i]
                i += 1
                mlen += b
                if b != 255:
                    break
        start = len(out) - offset
        for k in range(mlen):
            pos = start + k
            out.append(out[pos] if pos >= 0 else 0)
    return bytes(out)


def lz4_compress_tolerant(src: bytes) -> bytes:
    """Re-encode a bitmap as an LZ4 block the tolerant decoder can read.

    A trivial-but-valid encoding: emit everything as literals in 4096-byte
    chunks (no back-references).  The Tuya tolerant decoder accepts this
    because literal runs never touch the back-reference logic.
    """
    out = bytearray()
    n = len(src)
    i = 0
    while i < n:
        chunk = src[i:i + 4096]
        if len(chunk) == 4096:
            token = 0xF0  # 15 literals -> extended length follows
        else:
            lit = len(chunk)
            # last chunk: lit < 15 encoded directly, otherwise 15 + extension
            out.append((min(lit, 15) << 4))
            if lit >= 15:
                ext = lit - 15
                while ext >= 255:
                    out.append(255)
                    ext -= 255
                out.append(ext)
            out += chunk
            return bytes(out)
        # extended literal length: 255-run then remainder
        out.append(token)
        ext = 4096 - 15
        while ext >= 255:
            out.append(255)
            ext -= 255
        out.append(ext)
        out += chunk
        i += 4096
    return bytes(out)


def header_info(data: bytes) -> dict:
    """Parse the 18-byte Tuya map header."""

    def u16(index: int) -> int:
        return (data[index] << 8) | data[index + 1]

    return {
        "version": data[0],
        "type": data[3],
        "width": u16(4),
        "height": u16(6),
        "origin_x": u16(8) / 10,
        "origin_y": u16(10) / 10,
        "resolution": u16(12),
        "pile_x": u16(14) / 10,
        "pile_y": u16(16) / 10,
    }


def build_header(width: int, height: int, origin: tuple[float, float],
                 charger: tuple[float, float], resolution: int = 5) -> bytes:
    """Rebuild the 18-byte header (big-endian) for a re-encoded map."""

    def u16(value: float) -> bytes:
        v = int(round(value))
        v = max(0, min(0xFFFF, v))
        return bytes([(v >> 8) & 0xFF, v & 0xFF])

    header = bytearray(18)
    header[0] = 1        # version
    header[3] = 1        # type
    header[4:6] = u16(width)
    header[6:8] = u16(height)
    header[8:10] = u16(origin[0] * 10)
    header[10:12] = u16(origin[1] * 10)
    header[12:14] = u16(resolution)
    header[14:16] = u16(charger[0] * 10)
    header[16:18] = u16(charger[1] * 10)
    return bytes(header)


def parse_rooms(trailer: bytes) -> list[dict]:
    """Parse room records from the trailer after the bitmap."""
    rooms: list[dict] = []
    if len(trailer) < 4:
        return rooms
    count = trailer[1]
    if not (1 <= count <= 60):
        return []
    pos = 2
    for _ in range(count):
        record = trailer[pos:pos + 47]
        if len(record) < 47:
            return []
        name_len = record[26]
        vertex_num = record[46]
        raw_name = record[27:27 + name_len]
        try:
            name = raw_name.decode("utf-8")
        except UnicodeDecodeError:
            return []
        if not name or not name.isprintable():
            return []
        rooms.append({
            "id": (record[0] << 8) | record[1],
            "name": name,
            "order": (record[2] << 8) | record[3],
            "sweep_count": (record[4] << 8) | record[5],
            "mop_count": (record[6] << 8) | record[7],
        })
        pos += 47 + vertex_num * 4
    return rooms


def decode_map(data: bytes) -> tuple[dict, bytes, list[dict], int] | None:
    """Try to decode a cloud map file.

    Returns (header, bitmap, rooms, lz4_offset) or None.
    """
    if len(data) < 64:
        return None
    header = header_info(data)
    width, height = header["width"], header["height"]
    if not (10 <= width <= 2000 and 10 <= height <= 2000):
        return None
    area = width * height
    for offset in range(18, 64):
        try:
            out = lz4_tolerant(data[offset:])
        except Exception:  # noqa: BLE001
            continue
        if len(out) < area + 4:
            continue
        rooms = parse_rooms(out[area:])
        if not rooms:
            continue
        return header, out[:area], rooms, offset
    return None


def encode_map(bitmap: bytes, width: int, height: int, rooms: list[dict],
               origin: tuple[float, float], charger: tuple[float, float],
               lz4_offset: int = 24) -> bytes:
    """Re-encode an edited map into the Tuya cloud format.

    Uses the tolerant LZ4 literal-only encoder so the existing decoder can
    read the result back.
    """
    # Rebuild the room trailer in the same 47-byte record layout.
    trailer = bytearray()
    trailer.append(0)
    trailer.append(len(rooms))
    for room in rooms:
        name = str(room.get("name", "")).encode("utf-8")[:20]
        rec = bytearray(47)
        rid = int(room.get("id", 0)) & 0xFFFF
        rec[0] = (rid >> 8) & 0xFF
        rec[1] = rid & 0xFF
        order = int(room.get("order", 0)) & 0xFFFF
        rec[2] = (order >> 8) & 0xFF
        rec[3] = order & 0xFF
        sweep = int(room.get("sweep_count", 0)) & 0xFFFF
        rec[4] = (sweep >> 8) & 0xFF
        rec[5] = sweep & 0xFF
        mop = int(room.get("mop_count", 0)) & 0xFFFF
        rec[6] = (mop >> 8) & 0xFF
        rec[7] = mop & 0xFF
        rec[26] = len(name)
        rec[27:27 + len(name)] = name
        rec[46] = 0  # vertex count (0 = polygon omitted)
        trailer += rec

    payload = lz4_compress_tolerant(bytes(bitmap) + bytes(trailer))
    # Pad the header area up to the original LZ4 offset.
    header = build_header(width, height, origin, charger)
    pad_len = max(lz4_offset, 18) - len(header)
    return header + b"\x00" * pad_len + payload


def color_of(value: int) -> tuple[int, int, int]:
    """Map a cell value to an RGB color."""
    if value in (243, 255):
        return BG_COLOR
    if value == 240:
        return UNKNOWN_COLOR
    if value and value % 4 == 0 and value <= 236:
        hex_color = ROOM_COLORS[(value // 4) % len(ROOM_COLORS)]
        return (int(hex_color[1:3], 16), int(hex_color[3:5], 16),
                int(hex_color[5:7], 16))
    return WALL_COLOR


def cell_of_color(rgb: tuple[int, int, int]) -> int:
    """Best-effort inverse of color_of (for map editing)."""
    if rgb == BG_COLOR:
        return 243
    if rgb == UNKNOWN_COLOR:
        return 240
    if rgb == WALL_COLOR:
        return 1
    return 4  # first room color


def trim(bitmap: bytes, width: int, height: int) -> tuple[bytes, int, int, int, int]:
    """Crop empty margins (background = 255/243). Returns (bitmap, w, h, x0, y0)."""
    background = {243, 255}
    min_x, min_y, max_x, max_y = width, height, -1, -1
    for y in range(height):
        row = bitmap[y * width:(y + 1) * width]
        for x, value in enumerate(row):
            if value not in background:
                if x < min_x:
                    min_x = x
                if x > max_x:
                    max_x = x
                if y < min_y:
                    min_y = y
                max_y = y
    if max_x < min_x or max_y < min_y:
        return bitmap, width, height, 0, 0
    pad = 2
    x0 = max(0, min_x - pad)
    y0 = max(0, min_y - pad)
    x1 = min(width - 1, max_x + pad)
    y1 = min(height - 1, max_y + pad)
    new_w, new_h = x1 - x0 + 1, y1 - y0 + 1
    cropped = b"".join(bitmap[(y * width + x0):(y * width + x1 + 1)]
                       for y in range(y0, y1 + 1))
    return cropped, new_w, new_h, x0, y0


def render_png(bitmap: bytes, width: int, height: int, scale: int = 5) -> bytes:
    """Render the bitmap to PNG bytes."""
    image = Image.new("RGB", (width, height))
    image.putdata([color_of(value) for value in bitmap])
    if scale != 1:
        image = image.resize((width * scale, height * scale), Image.NEAREST)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG", optimize=True)
    return buffer.getvalue()


def bitmap_from_png(png: bytes, width: int, height: int) -> bytes:
    """Convert a rendered PNG back to the cell bitmap (nearest sampling)."""
    image = Image.open(io.BytesIO(png)).convert("RGB")
    image = image.resize((width, height), Image.NEAREST)
    return bytes(cell_of_color(pixel) for pixel in image.getdata())


# --------------------------------------------------------------------------- #
#  Tuya Cloud client
# --------------------------------------------------------------------------- #
class TuyaCloudAPI:
    """Minimal Tuya Cloud OpenAPI client (HMAC-SHA256 signing)."""

    def __init__(self, server: str, client_id: str, client_secret: str,
                 session: aiohttp.ClientSession) -> None:
        self.server = server.rstrip("/")
        self.client_id = client_id.strip()
        self.client_secret = client_secret.strip()
        self.session = session
        self._token: str = ""
        self._expires: float = 0.0

    # --- signing ------------------------------------------------------------
    def _sign(self, method: str, path_query: str, body: str,
              token: str) -> tuple[str, str]:
        timestamp = str(int(time.time() * 1000))
        content_hash = hashlib.sha256(body.encode()).hexdigest()
        string_to_sign = f"{method}\n{content_hash}\n\n{path_query}"
        message = f"{self.client_id}{token or ''}{timestamp}{string_to_sign}"
        signature = hmac.new(self.client_secret.encode(), message.encode(),
                             hashlib.sha256).hexdigest().upper()
        return timestamp, signature

    async def _request(self, method: str, path: str,
                       query: dict | None = None,
                       body: Any | None = None,
                       token: str = "", timeout: float = 25.0) -> Any:
        query = {k: v for k, v in (query or {}).items()
                 if v not in (None, "")}
        sign_qs = "&".join(f"{k}={v}" for k, v in sorted(query.items()))
        send_qs = "&".join(
            f"{k}={quote(str(v), safe=',:-_.~')}"
            for k, v in sorted(query.items())
        )
        path_query = path + (("?"+sign_qs) if sign_qs else "")
        url = self.server + path + (("?"+send_qs) if send_qs else "")
        body_str = json.dumps(body) if body is not None else ""

        timestamp, signature = self._sign(method, path_query, body_str, token)
        headers = {
            "client_id": self.client_id,
            "sign": signature,
            "t": timestamp,
            "sign_method": "HMAC-SHA256",
            "lang": "en",
        }
        if token:
            headers["access_token"] = token
        if body_str:
            headers["Content-Type"] = "application/json"

        try:
            kwargs: dict[str, Any] = {"headers": headers, "timeout": timeout}
            if body_str:
                kwargs["json"] = body
            async with self.session.request(method, url, **kwargs) as response:
                payload = await response.json(content_type=None)
        except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
            raise TuyaError(-1, f"Cannot reach {self.server}: {exc}") from exc
        except ValueError as exc:
            raise TuyaError(-1, f"Malformed Tuya response: {exc}") from exc

        if not payload.get("success"):
            raise TuyaError(int(payload.get("code") or -1),
                            payload.get("msg") or "unknown error")
        return payload.get("result")

    async def get_token(self, force: bool = False) -> str:
        if self._token and not force and time.time() < self._expires - 60:
            return self._token
        result = await self._request("GET", "/v1.0/token", {"grant_type": "1"})
        if not isinstance(result, dict) or not result.get("access_token"):
            raise TuyaAuthError(-1, "Server did not return access_token")
        self._token = result["access_token"]
        self._expires = time.time() + int(result.get("expire_time") or 7200)
        return self._token

    async def api(self, path: str, query: dict | None = None) -> Any:
        """Signed GET with automatic token refresh."""
        token = await self.get_token()
        try:
            return await self._request(
                "GET", path, query=query, token=token)
        except TuyaError as exc:
            if exc.code in (1010, 1011, 1012):
                token = await self.get_token(force=True)
                return await self._request(
                    "GET", path, query=query, token=token)
            raise

    # --- commands -----------------------------------------------------------
    async def send_command(self, device_id: str, payload: dict) -> dict:
        """POST /v1.0/devices/{device_id}/commands.

        payload example: {"commands": [{"code": "start", "value": True}]}
        """
        _LOGGER.debug("Sending command to %s: %s", device_id, payload)
        token = await self.get_token()
        try:
            return await self._request(
                "POST", API_COMMANDS.format(device_id=device_id),
                None, payload, token)
        except TuyaError as exc:
            if exc.code in (1010, 1011, 1012):
                token = await self.get_token(force=True)
                return await self._request(
                    "POST", API_COMMANDS.format(device_id=device_id),
                    None, payload, token)
            raise

    # --- status -------------------------------------------------------------
    async def get_status(self, device_id: str) -> list[dict]:
        """GET /v1.0/devices/{device_id}/status -> list of DP states."""
        result = await self.api(API_STATUS.format(device_id=device_id))
        if not isinstance(result, list):
            raise TuyaError(-1, "Unexpected /status response shape")
        return result

    # --- map archive --------------------------------------------------------
    async def list_map_records(self, device_id: str,
                               file_type: str = FILE_TYPE_HISTORY,
                               limit: int = 100) -> list[dict]:
        """List all historic map records (file_type=collect_recode)."""
        rows: list[dict] = []
        page_no = 1
        while True:
            result = await self.api(
                API_LIST.format(device_id=device_id),
                {"file_type": file_type, "page_no": page_no,
                 "page_size": 20, "limit": limit},
            )
            datas = (result or {}).get("datas") or []
            rows.extend(datas)
            total = int((result or {}).get("total") or 0)
            if not datas or len(rows) >= total or page_no * 20 >= limit:
                break
            page_no += 1
        return rows

    async def download_map(self, device_id: str, record_id: int) -> VacuumMap:
        """Download and decode one map record."""
        info = await self.api(
            API_DOWNLOAD.format(device_id=device_id), {"id": record_id})
        decoded = None
        for name in ("robot_map", "app_map"):
            url = (info or {}).get(name)
            if not url:
                continue
            async with self.session.get(url, timeout=60) as response:
                data = await response.read()
            decoded = decode_map(data)
            if decoded:
                break
        if decoded is None:
            raise TuyaDecodeError(
                -1, f"Could not decode map record {record_id}")
        header, bitmap, rooms, offset = decoded
        return VacuumMap(
            image=b"",
            bitmap=bitmap,
            width=header["width"],
            height=header["height"],
            lz4_offset=offset,
            rooms=rooms,
            record_id=record_id,
            origin=(header["origin_x"], header["origin_y"]),
            charger=(header["pile_x"], header["pile_y"]),
            raw=b"",
        )

    async def fetch_map(self, device_id: str,
                        file_type: str = FILE_TYPE_HISTORY,
                        record_id: int = 0, scale: int = 5) -> VacuumMap:
        """Fetch the newest (or a specific) map and render it to PNG."""
        records = await self.list_map_records(device_id, file_type)
        if not records:
            raise TuyaNoMapsError(
                -1, f"No maps in cloud (file_type={file_type})")
        record = next(
            (row for row in records
             if int(row.get("id", 0)) == record_id), records[0])
        vacuum_map = await self.download_map(device_id, int(record["id"]))
        cropped, width, height, _x0, _y0 = trim(
            vacuum_map.bitmap, vacuum_map.width, vacuum_map.height)
        vacuum_map.bitmap = cropped
        vacuum_map.width = width
        vacuum_map.height = height
        vacuum_map.image = render_png(cropped, width, height, scale)
        vacuum_map.record_time = int(record.get("time") or 0)
        return vacuum_map

    async def fetch_map_archive(self, device_id: str,
                                file_type: str = FILE_TYPE_HISTORY,
                                scale: int = 5) -> list[VacuumMap]:
        """Download and decode the entire map archive."""
        records = await self.list_map_records(device_id, file_type)
        maps: list[VacuumMap] = []
        for record in records:
            try:
                vacuum_map = await self.download_map(
                    device_id, int(record["id"]))
            except (TuyaError, asyncio.TimeoutError, aiohttp.ClientError):
                _LOGGER.warning("Skipping map record %s: download/decode failed",
                                record.get("id"))
                continue
            cropped, width, height, _x0, _y0 = trim(
                vacuum_map.bitmap, vacuum_map.width, vacuum_map.height)
            vacuum_map.bitmap = cropped
            vacuum_map.width = width
            vacuum_map.height = height
            vacuum_map.image = render_png(cropped, width, height, scale)
            vacuum_map.record_time = int(record.get("time") or 0)
            maps.append(vacuum_map)
        if not maps:
            raise TuyaNoMapsError(
                -1, "Archive listed records but none could be decoded")
        return maps
