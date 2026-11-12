#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
tuya_map_ha.py — карта робота-пылесоса из облака Tuya (без mobile API).

Почему отдельный скрипт: для Tuvio TR04MLBB Cloud OpenAPI не отдаёт realtime-карту,
а mobile API не содержит истории уборок. Но в облаке лежат файлы карт
(`/v1.0/users/sweepers/file/<id>/list`), и файл `robot_map` из `/download`
распаковывается собственным LZ4-декодером Tuya (первые 24 байта — заголовок,
дальше LZ4-поток с нулевым префиксом, в конце — список комнат с именами).

Скрипт берёт последнюю карту, декодирует, рисует PNG и сохраняет JSON с комнатами.

Запуск:  python tuya_map_ha.py
Ключи берутся из config.json (client_id / client_secret / region).
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

import tuya_export as te

DEVICE_DEFAULT = "bf3b3caa50d885e8992jln"
LIST_PATH = "/v1.0/users/sweepers/file/{device}/list"
DOWNLOAD_PATH = "/v1.0/users/sweepers/file/{device}/download"

ROOM_COLORS = [
    "#F9424F", "#FDD02B", "#46A890", "#208CFF", "#FA7A80", "#A8E772",
    "#49F9CA", "#7CF8FF", "#F3A0A4", "#79E420", "#65EAF3", "#A188F8",
    "#F8C6A1", "#BCFF83", "#5CDBFA", "#EEBAFC",
]
BG_COLOR = (44, 50, 64)
WALL_COLOR = (255, 255, 255)
UNKNOWN_COLOR = (120, 120, 120)


def _init_stdout() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        except Exception:
            pass


# --------------------------------------------------------------------------- #
#  LZ4 (вариант Tuya: допускаются ссылки в нулевой префикс)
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


# --------------------------------------------------------------------------- #
#  Разбор заголовка и комнат
# --------------------------------------------------------------------------- #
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
            "fan": (record[22] << 8) | record[23],
            "water_level": (record[24] << 8) | record[25],
        })
        pos += 47 + vertex_num * 4
    return rooms


def decode_map(data: bytes) -> tuple[dict, bytes, list[dict], int] | None:
    header = header_info(data)
    width, height = header["width"], header["height"]
    area = width * height
    for offset in range(18, 64):
        try:
            out = lz4_tolerant(data[offset:])
        except Exception:  # noqa: BLE001
            continue
        if len(out) < area + 2:
            continue
        rooms = parse_rooms(out[area:])
        if rooms:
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


def render(bitmap: bytes, width: int, height: int, scale: int = 5):
    from PIL import Image  # noqa: WPS433

    image = Image.new("RGB", (width, height))
    image.putdata([color_of(b) for b in bitmap])
    return image.resize((width * scale, height * scale), Image.NEAREST)


# --------------------------------------------------------------------------- #
#  Облако
# --------------------------------------------------------------------------- #
def make_client() -> te.TuyaClient:
    cfg = te.load_config(Path(__file__).resolve().parent / "config.json")
    if not cfg.get("client_id") or not cfg.get("client_secret"):
        raise SystemExit("В config.json нет client_id / client_secret")
    return te.TuyaClient(cfg["client_id"], cfg["client_secret"],
                         region=cfg.get("region") or "auto", delay=0.0)


def list_maps(client: te.TuyaClient, device: str, file_type: str) -> list[dict]:
    result = client.api(LIST_PATH.format(device=device),
                        {"file_type": file_type, "page_no": 1, "page_size": 20})
    return (result or {}).get("datas") or []


def download(client: te.TuyaClient, device: str, record_id: int) -> dict:
    return client.api(DOWNLOAD_PATH.format(device=device), {"id": record_id}) or {}


def fetch_bytes(url: str) -> bytes:
    import urllib.request  # noqa: WPS433

    return urllib.request.urlopen(url, timeout=30).read()


def main(argv=None) -> int:
    _init_stdout()
    parser = argparse.ArgumentParser(description="Карта пылесоса Tuya из облака в PNG.")
    parser.add_argument("--device", default=DEVICE_DEFAULT)
    parser.add_argument("--record", type=int, default=0, help="ID карты (по умолчанию последняя)")
    parser.add_argument("--file-type", choices=("collect_recode", "pic", "auto"),
                        default="auto")
    parser.add_argument("--out-dir", default=".")
    parser.add_argument("--scale", type=int, default=5)
    args = parser.parse_args(argv)

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    client = make_client()
    client.get_token()

    file_types = ([args.file_type] if args.file_type != "auto"
                  else ["collect_recode", "pic"])
    chosen = None
    for file_type in file_types:
        records = list_maps(client, args.device, file_type)
        if not records:
            print(f"  • {file_type}: записей нет")
            continue
        print(f"  • {file_type}: {len(records)} записей, последняя {records[0]['id']}")
        chosen = (file_type, records[0])
        break

    if chosen is None:
        print("В облаке нет карт для этого устройства.")
        return 1

    file_type, record = chosen
    record_id = args.record or int(record["id"])
    print(f"\nБеру карту id={record_id} (file_type={file_type}, "
          f"{datetime.fromtimestamp(record.get('time', 0)):%d.%m.%Y %H:%M})")

    info = download(client, args.device, record_id)
    print("Файлы карты:", ", ".join(info.keys()))

    decoded = None
    for name in ("robot_map", "app_map"):
        url = info.get(name)
        if not url:
            continue
        data = fetch_bytes(url)
        print(f"  • {name}: {len(data)} байт")
        decoded = decode_map(data)
        if decoded:
            print(f"    декодировано (заголовок {decoded[3]} байт)")
            break

    if decoded is None:
        print("\nНе удалось декодировать карту (неожиданный формат).")
        return 1

    header, bitmap, rooms, offset = decoded
    image = render(bitmap, header["width"], header["height"], args.scale)

    png_path = out_dir / "tuya_map.png"
    image.save(png_path)
    history_dir = out_dir / "history"
    history_dir.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    image.save(history_dir / f"tuya_map_{stamp}.png")

    meta = {
        "device": args.device,
        "record_id": record_id,
        "file_type": file_type,
        "map_time": record.get("time"),
        "width": header["width"],
        "height": header["height"],
        "origin": [header["origin_x"], header["origin_y"]],
        "charger": [header["pile_x"], header["pile_y"]],
        "lz4_header_offset": offset,
        "rooms": rooms,
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    (out_dir / "tuya_map.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"\nГотово: {png_path} ({image.size[0]}x{image.size[1]})")
    print("Комнаты: " + ", ".join(f"{r['id']}:{r['name']}" for r in rooms))
    print(f"Метаданные: {out_dir / 'tuya_map.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
