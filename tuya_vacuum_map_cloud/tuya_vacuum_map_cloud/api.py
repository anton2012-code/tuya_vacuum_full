"""Tuya Cloud API + декодер карт для интеграции Tuya Vacuum Map (Cloud)."""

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

_LOGGER = logging.getLogger(__name__)

API_LIST = "/v1.0/users/sweepers/file/{device}/list"
API_DOWNLOAD = "/v1.0/users/sweepers/file/{device}/download"

ROOM_COLORS = [
    "#F9424F", "#FDD02B", "#46A890", "#208CFF", "#FA7A80", "#A8E772",
    "#49F9CA", "#7CF8FF", "#F3A0A4", "#79E420", "#65EAF3", "#A188F8",
    "#F8C6A1", "#BCFF83", "#5CDBFA", "#EEBAFC",
]
BG_COLOR = (44, 50, 64)
WALL_COLOR = (255, 255, 255)
UNKNOWN_COLOR = (120, 120, 120)


class TuyaError(Exception):
    """Ошибка Tuya Cloud API."""

    def __init__(self, code: int, message: str) -> None:
        self.code = code
        self.message = message
        super().__init__(f"[{code}] {message}")


class TuyaAuthError(TuyaError):
    """Неверные ключи/регион."""


class TuyaNoMapsError(TuyaError):
    """В облаке нет карт для устройства."""


class TuyaDecodeError(TuyaError):
    """Карта не декодируется."""


@dataclass
class VacuumMap:
    """Готовая карта пылесоса."""

    image: bytes
    width: int
    height: int
    rooms: list[dict] = field(default_factory=list)
    record_id: int = 0
    record_time: int = 0
    origin: tuple[float, float] = (0.0, 0.0)
    charger: tuple[float, float] = (0.0, 0.0)


# --------------------------------------------------------------------------- #
#  LZ4 (вариант Tuya: ссылки могут уходить в нулевой префикс)
# --------------------------------------------------------------------------- #
def lz4_tolerant(src: bytes) -> bytes:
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


def header_info(data: bytes) -> dict:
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


def parse_rooms(trailer: bytes) -> list[dict]:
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


def color_of(value: int) -> tuple[int, int, int]:
    if value in (243, 255):
        return BG_COLOR
    if value == 240:
        return UNKNOWN_COLOR
    if value and value % 4 == 0 and value <= 236:
        hex_color = ROOM_COLORS[(value // 4) % len(ROOM_COLORS)]
        return (int(hex_color[1:3], 16), int(hex_color[3:5], 16), int(hex_color[5:7], 16))
    return WALL_COLOR


def trim(bitmap: bytes, width: int, height: int) -> tuple[bytes, int, int, int, int]:
    """Обрезает пустые поля вокруг плана (фон = 255/243).

    Возвращает (bitmap, width, height, x0, y0).
    """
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
    image = Image.new("RGB", (width, height))
    image.putdata([color_of(value) for value in bitmap])
    image = image.resize((width * scale, height * scale), Image.NEAREST)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG", optimize=True)
    return buffer.getvalue()


# --------------------------------------------------------------------------- #
#  Клиент Tuya Cloud
# --------------------------------------------------------------------------- #
class TuyaCloudApi:
    """Минимальный клиент Tuya Cloud OpenAPI (HMAC-SHA256)."""

    def __init__(self, server: str, client_id: str, client_secret: str,
                 session: aiohttp.ClientSession) -> None:
        self.server = server.rstrip("/")
        self.client_id = client_id.strip()
        self.client_secret = client_secret.strip()
        self.session = session
        self._token: str = ""
        self._expires: float = 0.0

    # --- подпись -----------------------------------------------------------
    def _sign(self, method: str, path_query: str, body: str, token: str) -> tuple[str, str]:
        timestamp = str(int(time.time() * 1000))
        content_hash = hashlib.sha256(body.encode()).hexdigest()
        string_to_sign = f"{method}\n{content_hash}\n\n{path_query}"
        message = f"{self.client_id}{token or ''}{timestamp}{string_to_sign}"
        signature = hmac.new(self.client_secret.encode(), message.encode(),
                             hashlib.sha256).hexdigest().upper()
        return timestamp, signature

    async def _request(self, method: str, path: str, query: dict | None = None,
                       token: str = "", timeout: float = 25.0) -> Any:
        query = {k: v for k, v in (query or {}).items() if v not in (None, "")}
        sign_qs = "&".join(f"{k}={v}" for k, v in sorted(query.items()))
        send_qs = "&".join(
            f"{k}={quote(str(v), safe=',:-_.~')}"
            for k, v in sorted(query.items())
        )
        path_query = path + (("?" + sign_qs) if sign_qs else "")
        url = self.server + path + (("?" + send_qs) if send_qs else "")

        timestamp, signature = self._sign(method, path_query, "", token)
        headers = {
            "client_id": self.client_id,
            "sign": signature,
            "t": timestamp,
            "sign_method": "HMAC-SHA256",
            "lang": "en",
        }
        if token:
            headers["access_token"] = token

        try:
            async with self.session.request(method, url, headers=headers,
                                            timeout=timeout) as response:
                payload = await response.json(content_type=None)
        except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
            raise TuyaError(-1, f"Нет связи с {self.server}: {exc}") from exc
        except ValueError as exc:
            raise TuyaError(-1, f"Некорректный ответ Tuya: {exc}") from exc

        if not payload.get("success"):
            raise TuyaError(int(payload.get("code") or -1),
                            payload.get("msg") or "unknown error")
        return payload.get("result")

    async def get_token(self, force: bool = False) -> str:
        if self._token and not force and time.time() < self._expires - 60:
            return self._token
        result = await self._request("GET", "/v1.0/token", {"grant_type": "1"})
        if not isinstance(result, dict) or not result.get("access_token"):
            raise TuyaAuthError(-1, "Сервер не вернул access_token")
        self._token = result["access_token"]
        self._expires = time.time() + int(result.get("expire_time") or 7200)
        return self._token

    async def api(self, path: str, query: dict | None = None) -> Any:
        token = await self.get_token()
        try:
            return await self._request("GET", path, query, token)
        except TuyaError as exc:
            if exc.code in (1010, 1011, 1012):
                token = await self.get_token(force=True)
                return await self._request("GET", path, query, token)
            raise

    # --- карта -------------------------------------------------------------
    async def fetch_map(self, device_id: str, file_type: str = "collect_recode",
                        record_id: int = 0, scale: int = 5) -> VacuumMap:
        records = await self.api(API_LIST.format(device=device_id),
                                 {"file_type": file_type, "page_no": 1, "page_size": 20})
        rows = (records or {}).get("datas") or []
        if not rows:
            raise TuyaNoMapsError(-1, f"В облаке нет карт (file_type={file_type})")

        record = next((row for row in rows if int(row.get("id", 0)) == record_id), rows[0])
        info = await self.api(API_DOWNLOAD.format(device=device_id),
                              {"id": record["id"]})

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
            raise TuyaDecodeError(-1, "Не удалось декодировать файл карты")

        header, bitmap, rooms, _offset = decoded
        bitmap, width, height, _x0, _y0 = trim(
            bitmap, header["width"], header["height"])
        png = render_png(bitmap, width, height, scale)
        return VacuumMap(
            image=png,
            width=width,
            height=height,
            rooms=rooms,
            record_id=int(record["id"]),
            record_time=int(record.get("time") or 0),
            origin=(header["origin_x"], header["origin_y"]),
            charger=(header["pile_x"], header["pile_y"]),
        )
