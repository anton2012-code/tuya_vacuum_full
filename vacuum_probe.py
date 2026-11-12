#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
vacuum_probe.py — диагностика интеграции Tuya Vacuum Maps (jaidenlabelle/tuya-vacuum-maps).

Интеграция показывает в Home Assistant только «Unknown error occurred.» — это общая
ловушка для всех ошибок, кроме четырёх известных. Этот скрипт повторяет тот же
запрос, что делает интеграция:

    GET /v1.0/users/sweepers/file/<Device ID>/realtime-map

и показывает настоящий ответ Tuya (код ошибки, текст, список файлов карты).
Использует ключи из config.json (как tuya_export.py) — только стандартная библиотека.

Примеры:
    python vacuum_probe.py                      # взять пылесос из последней выгрузки
    python vacuum_probe.py --device bf1234...   # явно указать Device ID
    python vacuum_probe.py --all-regions        # сравнить ответы всех Data Center'ов
    python vacuum_probe.py --out map_dump       # куда сохранить файлы карты
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

import tuya_export as te

API_PATH = "/v1.0/users/sweepers/file/{device_id}/realtime-map"

# Что означают коды Tuya, которые интеграция не распознаёт
CODE_HINTS = {
    28841107: "Data Center не активен — в интеграции выбран не тот Server (по умолчанию "
              "Western America!). Нужен Central Europe.",
    28841101: "API «Sweeping Robot Open Service» не авторизован в проекте: "
              "iot.tuya.com → Cloud → проект → Service API → Authorize.",
    28841002: "Истёк пробный/платный план Cloud Development: продлите план в консоли Tuya.",
    1106: "Нет прав на API или неверный Device ID (интеграция показывает это как "
          "«Invalid Device ID»).",
    2007: "Запрос ушёл не в тот Data Center (cross-region access).",
    2009: "Неверный Client ID (Access ID).",
    1004: "Неверный Client Secret.",
}


def _fmt_json(obj, limit: int = 4000) -> str:
    text = json.dumps(obj, ensure_ascii=False, indent=2)
    return text if len(text) <= limit else text[:limit] + "\n… (обрезано)"


def _csv_delimiter(path: Path) -> str:
    try:
        with path.open("r", encoding="utf-8-sig") as handle:
            return ";" if ";" in handle.readline() else ","
    except OSError:
        return ";"


def find_vacuums(folder: Path) -> list[dict]:
    """Ищет устройства-пылесосы в CSV, которые сохранил tuya_export.py."""
    found: list[dict] = []
    files = sorted(folder.glob("tuya_devices_*.csv"), key=lambda p: p.stat().st_mtime, reverse=True)
    for path in files:
        try:
            with path.open("r", encoding="utf-8-sig", newline="") as handle:
                for row in csv.DictReader(handle, delimiter=_csv_delimiter(path)):
                    name = (row.get("name") or "").strip()
                    category = (row.get("category") or "").strip().lower()
                    product = (row.get("product_name") or "").strip()
                    low = f"{name} {product}".lower()
                    is_vacuum = (
                        category == "sd"
                        or "vacuum" in low
                        or "robot" in low
                        or "пылес" in low
                        or "робот-пылес" in low
                    )
                    if is_vacuum:
                        found.append({
                            "id": (row.get("id (Device ID)") or row.get("id") or "").strip(),
                            "name": name or product or "(без имени)",
                            "category": category,
                            "online": (row.get("online") or "").strip(),
                            "file": path.name,
                        })
        except OSError:
            continue
    # убрать дубликаты по id, свежие файлы первыми
    unique: dict[str, dict] = {}
    for item in found:
        if item["id"] and item["id"] not in unique:
            unique[item["id"]] = item
    return list(unique.values())


def download(url: str, timeout: int = 30) -> tuple[int, bytes, str]:
    request = urllib.request.Request(url, headers={"User-Agent": "vacuum-probe/1.0"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, response.read(), ""
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read(), ""
    except (urllib.error.URLError, OSError) as exc:
        return 0, b"", str(exc)


def layout_header(data: bytes) -> dict:
    """Разбор заголовка layout-карты так же, как это делает tuya-vacuum."""
    if len(data) < 24:
        return {"error": f"файл слишком короткий ({len(data)} байт)"}
    # библиотека читает 48 hex-символов = 24 байта, пары байт (старший байт первый)
    def pair(index: int) -> int:
        hi, lo = data[index * 2], data[index * 2 + 1]
        return (hi << 8) + lo

    return {
        "version": data[0],
        "type": data[3],
        "width": pair(2),
        "height": pair(3),
        # библиотека делит эти значения на 10 (shrink_number)
        "origin_x": pair(4) / 10,
        "origin_y": pair(5) / 10,
        "resolution": pair(6),
        "pile_x": pair(7) / 10,
        "pile_y": pair(8) / 10,
        "total_count": int.from_bytes(data[18:22], "big"),
        "length_after_compression": pair(11),
    }


def describe_map(map_type: int, data: bytes) -> str:
    if map_type == 0:
        header = layout_header(data)
        text = "layout: " + ", ".join(f"{k}={v}" for k, v in header.items())
        version = header.get("version")
        if version in (0, 1, 152):
            if version in (0, 1) and not header.get("length_after_compression"):
                text += "\n        → карта не сжата: библиотека 0.1.8 такой формат не поддерживает"
        else:
            text += f"\n        → версия карты {version} не поддерживается (ожидается 0, 1 или 152)"
        return text
    head = data[:26].hex()
    return f"path: первые 26 байт = {head}"


def list_history(client: te.TuyaClient, device_id: str) -> tuple[dict | None, str]:
    """Исторические карты (file_type=pic) — интеграция их не использует, но они есть."""
    try:
        data = client.api(f"/v1.0/users/sweepers/file/{device_id}/list",
                          {"file_type": "pic", "page_no": 1, "page_size": 5})
        return data, ""
    except te.TuyaError as exc:
        return None, f"[{exc.code}] {exc.msg}"


def call_api(client: te.TuyaClient, device_id: str) -> dict:
    try:
        result = client.api(API_PATH.format(device_id=device_id))
        return {"ok": True, "result": result}
    except te.TuyaError as exc:
        return {"ok": False, "code": exc.code, "msg": exc.msg}


def print_hint(code: int, msg: str) -> None:
    hint = CODE_HINTS.get(code)
    if hint:
        print(f"    → {hint}")
    elif "not subscribed" in msg.lower():
        print("    → Нужно авторизовать API «Sweeping Robot Open Service» в проекте.")
    elif "expired" in msg.lower():
        print("    → Истёк план Cloud Development в консоли Tuya.")
    elif "suspended" in msg.lower():
        print("    → Неверный Data Center (Server) в интеграции.")


def main(argv=None) -> int:
    te._init_stdout()
    parser = argparse.ArgumentParser(
        prog="vacuum_probe.py",
        description="Показать реальный ответ Tuya Cloud на запрос карты пылесоса "
                    "(диагностика интеграции Tuya Vacuum Maps).",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""Примеры:
  python vacuum_probe.py
  python vacuum_probe.py --device bf1234567890abcdef
  python vacuum_probe.py --all-regions
""")
    parser.add_argument("--device", default="", help="Device ID пылесоса (по умолчанию — из CSV)")
    parser.add_argument("--config", default="", help="Путь к config.json с ключами")
    parser.add_argument("--out", default="map_dump", help="Папка для скачанных файлов карты")
    parser.add_argument("--all-regions", action="store_true",
                        help="Проверить все Data Center'ы и сравнить ответы")
    parser.add_argument("--timeout", type=int, default=30, help="Таймаут скачивания, сек")
    args = parser.parse_args(argv)

    script_dir = Path(__file__).resolve().parent
    config_path = Path(args.config).expanduser() if args.config else script_dir / "config.json"
    config = te.load_config(config_path)

    client_id = (config.get("client_id") or "").strip()
    secret = (config.get("client_secret") or "").strip()
    region = (config.get("region") or "auto").strip() or "auto"

    print("Диагностика Tuya Vacuum Maps\n")
    if not client_id:
        client_id = te.ask("Access ID (client_id)")
    if not secret:
        secret = te.ask("Access Secret (client_secret)", secret=True)

    client = te.TuyaClient(client_id, secret, region=te.resolve_region(region), delay=0.0)
    if client.region == "auto":
        key, host = client.detect_region(verbose=False)
        client.region, client.host = key, host
        print(f"  • регион: {key} — {te.REGIONS[key][1]} ({host})")
    else:
        print(f"  • регион: {client.region} — {te.REGIONS[client.region][1]} ({client.host})")

    device_id = args.device.strip()
    if not device_id:
        candidates = find_vacuums(script_dir) or find_vacuums(Path.cwd())
        if not candidates:
            print("\nНе нашёл пылесос в выгрузке tuya_devices_*.csv.")
            print("Запустите: python tuya_export.py   (или укажите --device ВАШ_DEVICE_ID)")
            return 2
        if len(candidates) > 1:
            print("\nВ выгрузке несколько похожих устройств:")
            for item in candidates:
                print(f"  - {item['name']}: {item['id']}  (онлайн: {item['online']})")
            print("\nУточните: python vacuum_probe.py --device <ID>")
            return 2
        device_id = candidates[0]["id"]
        print(f"  • устройство: {candidates[0]['name']} — {device_id}")

    print(f"\n  Запрос: GET {API_PATH.format(device_id=device_id)}")
    print(f"  Хост  : https://{client.host}\n")

    if args.all_regions:
        saved_host = client.host
        client.get_token()
        print("Ответ по Data Center'ам:")
        for key, (host, title) in te.REGIONS.items():
            client.host = host
            answer = call_api(client, device_id)
            if answer["ok"]:
                result = answer["result"]
                count = len(result) if isinstance(result, list) else "—"
                status = f"OK, файлов карты: {count}"
            else:
                status = f"[{answer['code']}] {answer['msg']}"
            print(f"  {title:<22} {status}")
        client.host = saved_host

    answer = call_api(client, device_id)
    if not answer["ok"]:
        print(f"Ошибка API {answer['code']}: {answer['msg']}")
        print_hint(answer["code"], answer["msg"])
        print("\nВ Home Assistant это и показывается как «Unknown error occurred.»")
        return 1

    result = answer["result"]
    print("Ответ Tuya: success = true")
    print(_fmt_json(result))

    if not result:
        print("\n  ! Список файлов карты пуст (result = null/[]).")
        print("    Так бывает у моделей без лидара и у роботов, которые передают карту")
        print("    в приложение по DP-протоколу (path_data / command_trans / request),")
        print("    а не через облачные файлы — интеграция тут бессильна.")
        print("    В Home Assistant это выглядит как «Unknown error occurred.» / "
              "'NoneType' object is not subscriptable.")

        history, error = list_history(client, device_id)
        if history is not None:
            total = history.get("total_count")
            print(f"\n    Для сравнения: в облаке есть история карт — {total} шт. (file_type=pic).")
            for row in (history.get("datas") or [])[:3]:
                stamp = datetime.fromtimestamp(row.get("time", 0)).strftime("%d.%m.%Y %H:%M")
                print(f"      • {stamp}   id={row.get('id')}")
            print("    Но интеграция запрашивает только realtime-карту, историю она не читает.")
        elif error:
            print(f"\n    История карт недоступна: {error}")
        return 1

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    print(f"\nСкачиваю файлы карты в {out_dir} …")

    has_layout = has_path = False
    for index, part in enumerate(result, 1):
        if not isinstance(part, dict):
            print(f"  ! элемент {index}: неожиданный формат {part!r}")
            continue
        map_type = part.get("map_type")
        url = part.get("map_url")
        print(f"\n  [{index}] map_type={map_type}")
        if not url:
            print("      ! нет map_url")
            continue
        status, data, error = download(url, timeout=args.timeout)
        if error:
            print(f"      ! не удалось скачать: {error}")
            continue
        print(f"      HTTP {status or '—'}, {len(data)} байт, "
              f"sha256={hashlib.sha256(data).hexdigest()[:16]}…")
        suffix = "layout" if map_type == 0 else "path" if map_type == 1 else f"type{map_type}"
        path = out_dir / f"map_{index}_{suffix}.bin"
        path.write_bytes(data)
        print(f"      сохранено: {path.name}")
        print("      " + describe_map(map_type, data).replace("\n", "\n      "))
        has_layout = has_layout or map_type == 0
        has_path = has_path or map_type == 1

    print("\nИтог:")
    if has_layout and has_path:
        print("  • layout и path на месте — данные есть, дальше всё зависит от версии формата.")
    elif has_layout and not has_path:
        print("  • есть только layout, path отсутствует.")
        print("    Версия 0.1.8 интеграции падает на этом с «'NoneType' object is not "
              "subscriptable»")
        print("    — это ошибка библиотеки, а не ваших ключей.")
    elif has_path and not has_layout:
        print("  • есть только path, layout отсутствует — это тоже приведёт к ошибке.")
    if not has_layout and not has_path:
        print("  • файлов карты нет — устройство не отдаёт realtime-map через API.")
    print("\nЕсли в ответе выше был код 28841101 / 28841002 / 28841107 — исправьте проект")
    print("в iot.tuya.com (подписка на API / план / Data Center) и повторите.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
