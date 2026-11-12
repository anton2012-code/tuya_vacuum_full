#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
tuya_mobile_probe.py — mobile API Tuya: история уборок и точки маршрута пылесоса.

Зачем: карта Tuvio TR04MLBB в Cloud OpenAPI недоступна (realtime-map = []),
но приложение Smart Life показывает её. Этот скрипт логинится как приложение
и пробует те же запросы, что делает панель робота:

    tuya.m.sweeper.cleaning.history.get  (v1.0)  — список уборок
    tuya.m.device.media.detail           (v2.0)  — точки маршрута (dataList)

Пароль вводится локально (скрыто). Сессия (sid/ecode/uid) может сохраняться
в mobile_session.json, чтобы не вводить пароль каждый раз.

Требования: pip install tuya-mobile
Запуск:  python tuya_mobile_probe.py --email <почта> --country 358
"""

from __future__ import annotations

import argparse
import asyncio
import getpass
import json
import os
import sys
import time
from pathlib import Path

import aiohttp

from tuya_mobile import TuyaMobileApp, TuyaPasswordClient
from tuya_mobile.errors import TuyaMobileError

DEVICE_DEFAULT = "bf3b3caa50d885e8992jln"
HISTORY_ACTION = "tuya.m.sweeper.cleaning.history.get"
DETAIL_ACTIONS = (("tuya.m.device.media.detail", "2.0"), ("tuya.m.device.media.detail", "1.0"))
SESSION_FILE = "mobile_session.json"


def _init_stdout() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        except Exception:
            pass


def _dump(value, limit: int = 4000) -> str:
    text = json.dumps(value, ensure_ascii=False, indent=2)
    return text if len(text) <= limit else text[:limit] + "\n… (обрезано)"


def _walk(value):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from _walk(child)
    elif isinstance(value, list):
        for child in value:
            yield from _walk(child)


# --------------------------------------------------------------------------- #
#  Сессия
# --------------------------------------------------------------------------- #
def _save_session(client, path: Path) -> None:
    data = {
        "sid": client.sid,
        "ecode": client.ecode,
        "uid": client.uid,
        "endpoint": client.mobile_url,
        "saved": int(time.time()),
    }
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def _load_session(client, path: Path) -> bool:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    if not data.get("sid") or not data.get("ecode") or not data.get("uid"):
        return False
    client.sid = data["sid"]
    client.ecode = data["ecode"]
    client.uid = data["uid"]
    if data.get("endpoint"):
        client.mobile_url = data["endpoint"]
    return True


# --------------------------------------------------------------------------- #
#  История уборок
# --------------------------------------------------------------------------- #
async def fetch_history(client, device: str) -> tuple[list, str]:
    now_ms = int(time.time() * 1000)
    now_s = int(time.time())
    variants = [
        ("мс, 365 дней", {"devId": device, "offset": 0, "limit": 20,
                          "startTime": now_ms - 365 * 86400 * 1000, "endTime": now_ms}),
        ("секунды, 365 дней", {"devId": device, "offset": 0, "limit": 20,
                               "startTime": now_s - 365 * 86400, "endTime": now_s}),
        ("мс, 0..сейчас", {"devId": device, "offset": 0, "limit": 20,
                           "startTime": 0, "endTime": now_ms}),
        ("без времени", {"devId": device, "offset": 0, "limit": 20}),
    ]
    for label, payload in variants:
        try:
            response = await client._call(HISTORY_ACTION, payload, version="1.0")
        except Exception as exc:  # noqa: BLE001
            print(f"  [{label}] ошибка: {type(exc).__name__}: {exc}")
            continue
        result = response.get("result") if isinstance(response, dict) else None
        datas = (result or {}).get("datas") or []
        total = (result or {}).get("totalCount")
        print(f"  [{label}] записей: {len(datas)} (totalCount={total})")
        if datas:
            print("  Ответ:")
            print(_dump(response))
            return datas, label
    return [], ""


def _parse_subrecord(value) -> int | None:
    """subRecordId — последние 5 цифр value (см. SDK: value последние 5 цифр)."""
    try:
        text = str(int(value))
    except (TypeError, ValueError):
        return None
    if len(text) < 5:
        return None
    return int(text[-5:])


# --------------------------------------------------------------------------- #
#  Точки маршрута
# --------------------------------------------------------------------------- #
async def fetch_detail(client, device: str, sub_id: int, size: int) -> list[str]:
    chunks: list[str] = []
    start = ""
    for _ in range(300):
        payload = {"devId": device, "subRecordId": sub_id, "start": start, "size": size}
        response = None
        last_error = None
        for action, version in DETAIL_ACTIONS:
            try:
                response = await client._call(action, payload, version=version)
                break
            except Exception as exc:  # noqa: BLE001
                last_error = exc
        if response is None:
            raise last_error or RuntimeError("media.detail не ответил")

        result = response.get("result") if isinstance(response, dict) else None
        if not isinstance(result, dict):
            result = response if isinstance(response, dict) else {}
        data_list = result.get("dataList") or []
        if not data_list:
            break
        chunks.extend(str(item) for item in data_list)
        if not result.get("hasNext"):
            break
        next_start = str(result.get("startRow") or "")
        if not next_start or next_start == start:
            break
        start = next_start
    return chunks


def decode_points(chunks: list[str], point_size: int) -> list[tuple[int, int, int]]:
    blob = bytes.fromhex("".join(chunks))
    points = []
    for offset in range(0, len(blob) - point_size + 1, point_size):
        if point_size == 3:
            x, y, kind = blob[offset], blob[offset + 1], blob[offset + 2]
        else:
            x = int.from_bytes(blob[offset:offset + 2], "big")
            y = int.from_bytes(blob[offset + 2:offset + 4], "big")
            kind = blob[offset + 4]
        points.append((x, y, kind))
    return points


def _plausible(points: list[tuple[int, int, int]]) -> bool:
    if not points:
        return False
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    return (max(xs) - min(xs) > 3) and (max(ys) - min(ys) > 3) and max(xs) < 60000


def render(points: list[tuple[int, int, int]], out: Path) -> str:
    if not points:
        return "точек нет"
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    scale = max(1, min(6, int(1400 / max(max_x - min_x, max_y - min_y, 1)) or 1))
    width = (max_x - min_x) * scale + 40
    height = (max_y - min_y) * scale + 40
    colors = {0: (120, 120, 120), 1: (0, 0, 0), 2: (0, 140, 255)}

    try:
        from PIL import Image, ImageDraw  # noqa: WPS433
    except ImportError:
        svg = [
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}">',
            '<rect width="100%" height="100%" fill="white"/>',
        ]
        for x, y, kind in points:
            px = (x - min_x) * scale + 20
            py = height - ((y - min_y) * scale + 20)
            color = "#%02x%02x%02x" % colors.get(kind, (255, 0, 255))
            svg.append(f'<rect x="{px}" y="{py}" width="{scale}" height="{scale}" fill="{color}"/>')
        svg.append("</svg>")
        svg_path = out.with_suffix(".svg")
        svg_path.write_text("\n".join(svg), encoding="utf-8")
        return f"SVG: {svg_path}"

    image = Image.new("RGB", (width, height), (255, 255, 255))
    draw = ImageDraw.Draw(image)
    for x, y, kind in points:
        px = (x - min_x) * scale + 20
        py = height - ((y - min_y) * scale + 20)
        draw.rectangle([px, py, px + scale, py + scale], fill=colors.get(kind, (255, 0, 255)))
    image.save(out)
    return f"PNG: {out}"


# --------------------------------------------------------------------------- #
#  Запасной путь: ID карт из облака -> media.detail
# --------------------------------------------------------------------------- #
def cloud_map_ids(device: str) -> list[int]:
    try:
        import tuya_export as te  # noqa: WPS433
    except ImportError:
        return []
    cfg_path = Path(__file__).resolve().parent / "config.json"
    cfg = te.load_config(cfg_path)
    if not cfg.get("client_id") or not cfg.get("client_secret"):
        return []
    client = te.TuyaClient(cfg["client_id"], cfg["client_secret"],
                           region=cfg.get("region") or "auto", delay=0.0)
    try:
        client.get_token()
        result = client.api(f"/v1.0/users/sweepers/file/{device}/list",
                            {"file_type": "pic", "page_no": 1, "page_size": 10})
    except te.TuyaError:
        return []
    ids = []
    for row in (result or {}).get("datas") or []:
        if row.get("id"):
            ids.append(int(row["id"]))
    return ids


# --------------------------------------------------------------------------- #
#  main
# --------------------------------------------------------------------------- #
async def run(args) -> int:
    session_path = Path(args.session_file)
    client = None
    session = aiohttp.ClientSession()
    try:
        password = args.password or os.environ.get("TUYA_MOBILE_PASSWORD") or ""
        app = TuyaMobileApp.TUYA_SMART if args.app == "tuya_smart" else TuyaMobileApp.SMART_LIFE
        client = TuyaPasswordClient.for_application(app, session, username=args.email)

        logged_in = False
        if not args.force_login and session_path.exists() and _load_session(client, session_path):
            print(f"Использую сохранённую сессию {session_path} (uid {client.uid}).")
            logged_in = True

        if not logged_in:
            if not password:
                password = getpass.getpass("Пароль приложения Tuya/Smart Life (ввод скрыт): ")
            if not password:
                print("Пароль не введён.")
                return 2
            try:
                login = await client.login_with_password(password, country_code=args.country)
            except TuyaMobileError as exc:
                print(f"\nНе удалось войти: {type(exc).__name__}: {exc}")
                print("Проверьте e-mail, пароль и код страны (Финляндия 358, РФ 7).")
                return 2
            print(f"Вход выполнен. uid: {login.uid}")
            print(f"Endpoint: {login.endpoint}")
            if not args.no_session:
                _save_session(client, session_path)
                print(f"Сессия сохранена в {session_path} (удалите файл, чтобы выйти).")

        device = args.device
        print(f"\nУстройство: {device}\n")

        print("1. История уборок:")
        records, label = await fetch_history(client, device)
        if records:
            print(f"   нашли через вариант «{label}»")
            for index, record in enumerate(records[:10], 1):
                print(f"   {index}. recordId={record.get('recordId')} "
                      f"value={record.get('value')} gmtCreate={record.get('gmtCreate')}")
        else:
            print("   записей нет\n")

        sub_ids: list[tuple[str, int]] = []
        for record in records:
            sub = _parse_subrecord(record.get("value"))
            if sub is not None:
                sub_ids.append((f"record {record.get('recordId')}", sub))
        if args.record:
            sub_ids.insert(0, ("--record", int(args.record)))

        if not sub_ids:
            print("2. Запасной путь: ID карт из облака (/list?file_type=pic)")
            cloud_ids = cloud_map_ids(device)
            print(f"   карт в облаке: {len(cloud_ids)}")
            sub_ids = [(f"cloud id {cid}", cid) for cid in cloud_ids[:5]]

        if not sub_ids:
            print("\nНечего разбирать: нет ни записей уборок, ни карт в облаке.")
            return 1

        print("\n2. Пробую точки маршрута (media.detail):")
        best = None
        for source, sub_id in sub_ids[:5]:
            try:
                chunks = await fetch_detail(client, device, sub_id, args.size)
            except Exception as exc:  # noqa: BLE001
                print(f"   {source}: ошибка {type(exc).__name__}: {exc}")
                continue
            if not chunks:
                print(f"   {source}: dataList пуст")
                continue
            blob_len = len(bytes.fromhex("".join(chunks)))
            print(f"   {source}: dataList={len(chunks)} строк, {blob_len} байт")
            for point_size in (3, 5):
                points = decode_points(chunks, point_size)
                print(f"      {point_size} байта/точка → {len(points)} точек, "
                      f"границы x={min(p[0] for p in points)}..{max(p[0] for p in points)}, "
                      f"y={min(p[1] for p in points)}..{max(p[1] for p in points)}")
            points3 = decode_points(chunks, 3)
            points5 = decode_points(chunks, 5)
            if _plausible(points3):
                best = (source, sub_id, chunks, points3, 3)
                break
            if _plausible(points5):
                best = (source, sub_id, chunks, points5, 5)
                break

        if best is None:
            print("\nНе удалось получить пригодные точки маршрута.")
            return 1

        source, sub_id, chunks, points, point_size = best
        out_dir = Path(args.out)
        out_dir.mkdir(parents=True, exist_ok=True)
        payload = {"device": device, "source": source, "subRecordId": sub_id,
                   "point_size": point_size, "points": points, "raw": chunks}
        json_path = out_dir / f"mobile_points_{sub_id}.json"
        json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        image_info = render(points, out_dir / f"mobile_map_{sub_id}.png")
        print(f"\nИсточник: {source}, subRecordId={sub_id}, точек: {len(points)}")
        print(f"Сохранено: {json_path}")
        print(f"Карта: {image_info}")
        return 0
    finally:
        await session.close()


def main(argv=None) -> int:
    _init_stdout()
    parser = argparse.ArgumentParser(
        prog="tuya_mobile_probe.py",
        description="Mobile API Tuya: история уборок и точки маршрута пылесоса.",
    )
    parser.add_argument("--email", required=True, help="E-mail аккаунта Smart Life/Tuya Smart")
    parser.add_argument("--country", default="7", help="Код страны аккаунта (358, 7, 49 …)")
    parser.add_argument("--app", choices=("smart_life", "tuya_smart"), default="smart_life")
    parser.add_argument("--device", default=DEVICE_DEFAULT, help="Device ID пылесоса")
    parser.add_argument("--record", default="", help="subRecordId вручную (если известен)")
    parser.add_argument("--size", type=int, default=500, help="Размер страницы dataList")
    parser.add_argument("--out", default="mobile_map", help="Папка для результата")
    parser.add_argument("--password", default="", help="Пароль (иначе спросит скрыто)")
    parser.add_argument("--session-file", default=SESSION_FILE, help="Файл сохранённой сессии")
    parser.add_argument("--force-login", action="store_true", help="Всегда входить по паролю")
    parser.add_argument("--no-session", action="store_true", help="Не сохранять сессию")
    args = parser.parse_args(argv)
    return asyncio.run(run(args))


if __name__ == "__main__":
    sys.exit(main())
