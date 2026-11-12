#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
tuya_export.py — выгрузка списка устройств из проекта Tuya IoT (iot.tuya.com).

Что делает:
  * авторизуется в Tuya Cloud API по Access ID / Access Secret вашего проекта;
  * находит все устройства проекта (и привязанных аккаунтов приложения);
  * добирает карточку каждого устройства (local_key, IP, uid и т.д.);
  * сохраняет CSV (открывается в Excel) и JSON (полные «сырые» данные).

Зависимостей нет — только стандартная библиотека Python 3.9+.
Скрипт работает ТОЛЬКО НА ЧТЕНИЕ: ничего в проекте не меняет и не удаляет.
"""

from __future__ import annotations

import argparse
import csv
import getpass
import hashlib
import hmac
import http.client
import json
import os
import sys
import time
import urllib.parse
from datetime import datetime
from pathlib import Path

VERSION = "1.0"

# Хосты данных (Data Center) Tuya. Ключи проекта работают только в «своём» регионе.
REGIONS = {
    "cn":   ("openapi.tuyacn.com",       "Китай"),
    "us":   ("openapi.tuyaus.com",       "Западная Америка"),
    "us-e": ("openapi-ueaz.tuyaus.com",  "Восточная Америка"),
    "eu":   ("openapi.tuyaeu.com",       "Центральная Европа"),
    "eu-w": ("openapi-weaz.tuyaeu.com",  "Западная Европа"),
    "in":   ("openapi.tuyain.com",       "Индия"),
    "sg":   ("openapi-sg.iotbing.com",   "Сингапур"),
}

# Колонки CSV: (ключ в данных, заголовок в файле)
COLUMNS = [
    ("n",            "#"),
    ("name",         "name"),
    ("id",           "id (Device ID)"),
    ("local_key",    "local_key"),
    ("category",     "category"),
    ("category_name", "category_name"),
    ("product_id",   "product_id"),
    ("product_name", "product_name"),
    ("model",        "model"),
    ("uuid",         "uuid"),
    ("mac",          "mac"),
    ("sn",           "sn"),
    ("ip",           "ip"),
    ("online",       "online"),
    ("sub",          "sub_device"),
    ("gateway_id",   "gateway_id"),
    ("node_id",      "node_id"),
    ("uid",          "uid"),
    ("owner_id",     "owner_id"),
    ("asset_id",     "asset_id"),
    ("time_zone",    "time_zone"),
    ("create_time",  "create_time"),
    ("active_time",  "active_time"),
    ("update_time",  "update_time"),
]

ERROR_HINTS = {
    1004: "Неверная подпись запроса: проверьте Access ID / Access Secret и регион (Data Center).",
    1009: "Неизвестный client_id: проверьте Access ID проекта.",
    1010: "Токен недействителен — скрипт обновит его автоматически (если ошибка осталась, проверьте ключи).",
    1011: "Токен истёк — скрипт обновит его автоматически.",
    1106: "Нет прав на этот API: включите нужный сервис в проекте (Service API) и привяжите аккаунт приложения.",
    2009: "Устройство не поддерживает запрошенные данные (нет DP/спецификаций).",
    28841105: "Устройство не найдено в проекте.",
    28841107: (
        "Data Center проекта не активен. Переключите Data Center в правом верхнем углу iot.tuya.com "
        "на тот, где создан проект и аккаунт приложения, либо активируйте этот Data Center в консоли "
        "(Cloud → Development → проект → Overview / Service API)."
    ),
}

REGION_STATUS_RU = {
    "ok": "проект активен",
    "suspended": "Data Center не активирован (28841107)",
    "permission": "нет прав на API (1106)",
    "no_token": "ключи не приняты",
    "error": "ошибка",
}


# --------------------------------------------------------------------------- #
#  Вспомогательные функции
# --------------------------------------------------------------------------- #
def _init_stdout() -> None:
    """Чтобы русский текст в консоли Windows не превращался в кракозябры."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        except Exception:
            pass


def _fmt_ts(value) -> str:
    """Unix-время (сек или мс) -> локальная дата-время 'YYYY-MM-DD HH:MM:SS'."""
    if not value:
        return ""
    try:
        ts = float(value)
        if ts > 1e12:      # миллисекунды
            ts /= 1000.0
        return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        return str(value)


def _explain(code: int, msg: str) -> str:
    low = str(msg).lower()
    if "data center is suspended" in low or code == 28841107:
        return ERROR_HINTS[28841107]
    if "clientid" in low or "client id" in low or "clientid is invalid" in low:
        return ("Неверный Access ID. Скопируйте Client ID проекта: "
                "iot.tuya.com → Cloud → Development → ваш проект → Overview.")
    if "secret" in low and "invalid" in low:
        return ("Неверный Access Secret. Скопируйте его на вкладке Overview проекта "
                "(кнопка показа/копирования секрета).")
    if "sign" in low and ("invalid" in low or "error" in low) or code == 1004:
        return ("Неверная подпись запроса: проверьте Access Secret и регион (Data Center) — "
                "ключи работают только в своём регионе.")
    if "permission" in low or "not authorized" in low or code == 1106:
        return ("Нет прав на этот API: включите сервис в iot.tuya.com → Cloud → ваш проект → "
                "Service API и привяжите аккаунт приложения (Devices → Link App Account). "
                "Если не помогает — проверьте регион: python tuya_export.py --diagnose")
    hint = ERROR_HINTS.get(code)
    if hint:
        return hint
    if "too many" in low or "frequency" in low or "limit" in low:
        return "Слишком частые запросы: увеличьте паузу (--delay) и повторите."
    return ""


class TuyaError(Exception):
    """Ошибка Tuya Cloud API (или сети)."""

    def __init__(self, code: int, msg: str, path: str = ""):
        self.code = code
        self.msg = str(msg)
        self.path = path
        super().__init__(f"[{code}] {self.msg}")

    def human(self) -> str:
        text = f"Ошибка API {self.code}: {self.msg}"
        if self.path:
            text += f"  ({self.path})"
        # у длинных «составных» сообщений подсказка уже внутри — не дублируем
        if len(self.msg) < 250:
            hint = _explain(self.code, self.msg)
            if hint and hint not in text:
                text += f"\n    → {hint}"
        return text


# --------------------------------------------------------------------------- #
#  Клиент Tuya Cloud API
# --------------------------------------------------------------------------- #
class TuyaClient:
    def __init__(self, client_id: str, secret: str, region: str = "auto",
                 timeout: int = 25, delay: float = 0.15, debug: bool = False):
        self.client_id = client_id.strip()
        self.secret = secret.strip()
        self.region = region
        self.timeout = timeout
        self.delay = delay
        self.debug = debug
        self.host = REGIONS[region][0] if region in REGIONS else None
        self.token = None
        self.token_expires = 0.0
        self.token_uid = ""

    # --- подпись запроса ---------------------------------------------------
    def _sign(self, method: str, path_query: str, body: str, token: str):
        """
        Подпись по актуальной схеме Tuya (HMAC-SHA256):
            stringToSign = METHOD + "\\n" + SHA256(body) + "\\n" + Headers + "\\n" + URL
            sign = HMAC-SHA256(client_id + access_token + t + stringToSign, secret)
        Поле nonce необязательное — не используем, чтобы не рассинхронизировать подпись.
        """
        t = str(int(time.time() * 1000))
        content_hash = hashlib.sha256(body.encode("utf-8")).hexdigest()
        string_to_sign = f"{method}\n{content_hash}\n\n{path_query}"
        message = f"{self.client_id}{token or ''}{t}{string_to_sign}"
        sign = hmac.new(self.secret.encode("utf-8"), message.encode("utf-8"),
                        hashlib.sha256).hexdigest().upper()
        return t, sign

    # --- низкоуровневый HTTP-запрос ---------------------------------------
    def _call(self, method: str, path: str, query: dict | None = None,
              body: str = "", with_token: bool = True):
        if not self.host:
            raise TuyaError(-1, "Регион (Data Center) не определён")

        query = {k: v for k, v in (query or {}).items() if v not in (None, "")}
        sign_qs = "&".join(f"{k}={v}" for k, v in sorted(query.items()))
        send_qs = "&".join(
            f"{k}={urllib.parse.quote(str(v), safe=',:-_.~')}"
            for k, v in sorted(query.items())
        )
        path_query = path + (("?" + sign_qs) if sign_qs else "")

        token = self.token if with_token else ""
        t, sign = self._sign(method, path_query, body, token)

        headers = {
            "client_id": self.client_id,
            "sign": sign,
            "t": t,
            "sign_method": "HMAC-SHA256",
            "lang": "en",
            "User-Agent": f"tuya-export/{VERSION}",
        }
        if body:
            headers["Content-Type"] = "application/json"
        if token:
            headers["access_token"] = token

        if self.debug:
            print(f"  → {method} https://{self.host}{path_query}")

        # http.client используется вместо urllib, чтобы имена заголовков
        # отправлялись ровно так, как их ждёт Tuya (без Capitalize).
        request_path = path + (("?" + send_qs) if send_qs else "")
        try:
            conn = http.client.HTTPSConnection(self.host, timeout=self.timeout)
            try:
                conn.request(method, request_path,
                             body=body.encode("utf-8") if body else None,
                             headers=headers)
                response = conn.getresponse()
                status = response.status
                raw = response.read().decode("utf-8", "replace")
            finally:
                conn.close()
        except (OSError, http.client.HTTPException) as exc:
            raise TuyaError(-1, f"Нет связи с {self.host}: {exc}", path) from exc

        try:
            data = json.loads(raw)
        except ValueError:
            raise TuyaError(-1, f"HTTP {status}: {raw[:200]!r}", path) from None

        if not data.get("success"):
            raise TuyaError(int(data.get("code") or -1), data.get("msg") or "unknown error", path)

        if self.delay:
            time.sleep(self.delay)
        return data.get("result")

    # --- токен -------------------------------------------------------------
    def get_token(self, force: bool = False) -> str:
        if self.token and not force and time.time() < self.token_expires - 60:
            return self.token
        result = self._call("GET", "/v1.0/token", {"grant_type": "1"}, with_token=False)
        if not isinstance(result, dict) or not result.get("access_token"):
            raise TuyaError(-1, "Сервер не вернул access_token", "/v1.0/token")
        self.token = result["access_token"]
        self.token_uid = result.get("uid") or ""
        self.token_expires = time.time() + int(result.get("expire_time") or 7200)
        return self.token

    def api(self, path: str, query: dict | None = None, attempts: int = 3):
        """GET-запрос с токеном, обновлением токена и повтором при сбоях сети."""
        last_error = None
        for attempt in range(attempts):
            try:
                self.get_token()          # продлевает токен заранее, если истёк
                return self._call("GET", path, query)
            except TuyaError as exc:
                last_error = exc
                token_problem = (
                    exc.code in (1010, 1011, 1012)
                    or ("token" in exc.msg.lower()
                        and ("invalid" in exc.msg.lower() or "expire" in exc.msg.lower()))
                )
                if token_problem and attempt == 0:
                    self.get_token(force=True)
                    continue
                if exc.code == -1 and attempt < attempts - 1:
                    time.sleep(1.5 * (attempt + 1))   # сеть/таймаут — пробуем ещё раз
                    continue
                raise
        raise last_error  # type: ignore[misc]

    # --- регион ------------------------------------------------------------
    def _probe(self) -> None:
        """
        Проверяет, что проект реально обслуживается в текущем Data Center.
        Токен Tuya выдаёт независимо от региона, поэтому «успешный токен» ещё
        ничего не значит — нужен настоящий запрос к данным проекта.
        """
        if self.token_uid:
            self.api(f"/v1.0/users/{self.token_uid}/devices", {"page_size": 1})
        else:
            self.api("/v1.0/iot-01/associated-users/devices", {"size": 1})

    def scan_regions(self, verbose: bool = True) -> list:
        """Проверяет все Data Center'ы и возвращает статусы: ok / suspended / permission / …"""
        results = []
        for key, (host, title) in REGIONS.items():
            self.host = host
            entry = {"key": key, "title": title, "host": host, "status": "", "detail": ""}
            try:
                self.get_token(force=True)
            except TuyaError as exc:
                entry["status"] = "no_token"
                entry["detail"] = f"[{exc.code}] {exc.msg}"
            else:
                try:
                    self._probe()
                    entry["status"] = "ok"
                except TuyaError as exc:
                    entry["detail"] = f"[{exc.code}] {exc.msg}"
                    if exc.code == 28841107:
                        entry["status"] = "suspended"
                    elif exc.code == 1106:
                        entry["status"] = "permission"
                    else:
                        entry["status"] = "error"
            if verbose:
                print(f"  • {title} ({host}): {REGION_STATUS_RU[entry['status']]}")
                if entry["detail"] and entry["status"] != "suspended":
                    print(f"      {entry['detail']}")
            results.append(entry)
        self.host = None
        return results

    def detect_region(self, verbose: bool = True) -> tuple[str, str]:
        """Оставляет Data Center, где проект активен (или хотя бы отвечает по правам)."""
        results = self.scan_regions(verbose=verbose)

        chosen = next((r for r in results if r["status"] == "ok"), None)
        if chosen is None:
            chosen = next((r for r in results if r["status"] == "permission"), None)
        if chosen is not None:
            self.region = chosen["key"]
            self.host = chosen["host"]
            self.get_token(force=True)
            if chosen["status"] == "permission" and verbose:
                print("  ! Data Center выбран предположительно: на этом хосте API не включён (1106).")
            return chosen["key"], chosen["host"]

        suspended = [r["title"] for r in results if r["status"] == "suspended"]
        no_token = [r["title"] for r in results if r["status"] == "no_token"]
        details = "\n    ".join(
            f"{r['title']} ({r['host']}): {REGION_STATUS_RU[r['status']]}"
            + (f" — {r['detail']}" if r["detail"] and r["status"] != "suspended" else "")
            for r in results
        )

        if suspended:
            raise TuyaError(
                28841107,
                "Ни в одном Data Center проект не активен (Data Center «suspended»).\n"
                "    Проверено:\n    " + details + "\n\n"
                "    Что сделать:\n"
                "    1. На iot.tuya.com переключите Data Center в правом верхнем углу страницы\n"
                "       на тот, где зарегистрирован аккаунт приложения (для России — обычно Central Europe).\n"
                "    2. Убедитесь, что проект создан в этом же Data Center и что на вкладке\n"
                "       Service API включены нужные сервисы (Smart Home Basic Service).\n"
                "    3. Привяжите аккаунт приложения уже с этим Data Center (Devices → Link App Account).\n"
                "    4. Запустите: python tuya_export.py --region eu   (или eu-w, us, us-e, in, sg, cn).",
            )
        if no_token:
            raise TuyaError(
                2009,
                "Ключи не приняты ни в одном Data Center — проверьте Access ID / Access Secret.\n"
                "    Проверено:\n    " + details,
            )
        raise TuyaError(
            -1,
            "Не удалось найти рабочий Data Center.\n    Проверено:\n    " + details,
        )


# --------------------------------------------------------------------------- #
#  Сбор данных
# --------------------------------------------------------------------------- #
def _merge(store: dict, items) -> None:
    """Склеивает записи об устройствах по id, заполняя пустые поля."""
    for item in items or []:
        if not isinstance(item, dict):
            continue
        dev_id = item.get("id") or item.get("device_id")
        if not dev_id:
            continue
        target = store.setdefault(dev_id, {})
        for key, value in item.items():
            if value is None or value == "" or value == [] or value == {}:
                continue
            if not target.get(key):
                target[key] = value


def _paged(client: TuyaClient, path: str, extra: dict, page_param: str,
           page_size: int) -> list:
    """Постраничное чтение списков (list / devices) по last_row_key."""
    collected: list = []
    last_key = None
    seen = set()
    for _ in range(500):
        query = dict(extra)
        query[page_param] = page_size
        if last_key:
            query["last_row_key"] = last_key
        result = client.api(path, query)

        if isinstance(result, list):          # старый формат: просто массив
            collected.extend(result)
            break
        if not isinstance(result, dict):
            break

        items = result.get("list") or result.get("devices") or []
        collected.extend(items)

        last_key = result.get("last_row_key")
        if not result.get("has_more") or not last_key or last_key in seen:
            break
        seen.add(last_key)
    return collected


def collect_devices(client: TuyaClient, uid: str | None = None) -> tuple[dict, list]:
    """Пробует несколько эндпоинтов списка устройств и объединяет результат."""
    store: dict = {}
    problems: list = []
    codes: list = []

    # 1) Все устройства проекта (все привязанные пользователи)
    try:
        items = _paged(client, "/v1.0/iot-01/associated-users/devices", {}, "size", 50)
        _merge(store, items)
        print(f"  • все устройства проекта: получено {len(items)}")
    except TuyaError as exc:
        codes.append(exc.code)
        problems.append(exc.human())

    if not uid:
        uid = client.token_uid or next(
            (d.get("uid") for d in store.values() if d.get("uid")), ""
        )

    # 2) Устройства пользователя (содержат local_key)
    if uid:
        try:
            items = _paged(client, "/v1.3/iot-03/devices",
                           {"source_type": "tuyaUser", "source_id": uid}, "page_size", 50)
            _merge(store, items)
            print(f"  • устройства пользователя {uid}: получено {len(items)}")
        except TuyaError as exc:
            codes.append(exc.code)
            problems.append(exc.human())

        try:
            items = _paged(client, f"/v1.0/users/{uid}/devices", {}, "page_size", 50)
            _merge(store, items)
            print(f"  • /v1.0/users/{uid}/devices: получено {len(items)}")
        except TuyaError as exc:
            codes.append(exc.code)
            problems.append(exc.human())

    if not store and problems:
        # Если все источники говорят «Data Center не активен» — сообщаем именно этот код,
        # чтобы вызывающая сторона могла перепроверить регион.
        code = 28841107 if codes and all(c == 28841107 for c in codes) else -1
        raise TuyaError(
            code,
            "Не удалось получить список устройств:\n    " + "\n    ".join(problems) +
            "\n\n    Если регион мог определиться неверно, выполните:\n"
            "    python tuya_export.py --diagnose   (или укажите --region eu / eu-w / us / us-e / in / sg / cn)",
        )
    return store, problems


def enrich_details(client: TuyaClient, store: dict, verbose: bool = True) -> list:
    """Догружает карточку каждого устройства (local_key, uid, ip, ...)."""
    errors = []
    ids = list(store)
    total = len(ids)
    for idx, dev_id in enumerate(ids, 1):
        if verbose:
            print(f"\r  • карточки устройств: {idx}/{total}", end="", flush=True)
        try:
            detail = client.api(f"/v1.0/devices/{dev_id}")
            if isinstance(detail, dict):
                _merge(store, [detail])
        except TuyaError as exc:
            errors.append(f"{dev_id}: [{exc.code}] {exc.msg}")
    if verbose and total:
        print()
    return errors


def enrich_factory(client: TuyaClient, store: dict, verbose: bool = True) -> list:
    """Батчами по 50 догружает MAC / UUID / SN (эндпоинт factory-infos)."""
    errors = []
    ids = list(store)
    if not ids:
        return errors
    for start in range(0, len(ids), 50):
        chunk = ids[start:start + 50]
        try:
            result = client.api("/v1.0/devices/factory-infos",
                                {"device_ids": ",".join(chunk)})
            if isinstance(result, list):
                for item in result:
                    if isinstance(item, dict) and item.get("id"):
                        _merge(store, [item])
            elif verbose:
                print("  ! factory-infos: неожиданный формат ответа, пропускаю")
        except TuyaError as exc:
            errors.append(f"factory-infos: {exc.human()}")
            if verbose:
                print(f"\n  ! MAC/SN получить не удалось: [{exc.code}] {exc.msg}")
            break
    return errors


def fetch_specs(client: TuyaClient, store: dict) -> tuple[dict, list]:
    """Опционально: спецификации устройств (DP) для JSON-файла."""
    specs, errors = {}, []
    for dev_id in store:
        try:
            specs[dev_id] = client.api(f"/v1.1/devices/{dev_id}/specifications")
        except TuyaError as exc:
            errors.append(f"{dev_id}: [{exc.code}] {exc.msg}")
    return specs, errors


# --------------------------------------------------------------------------- #
#  Сохранение
# --------------------------------------------------------------------------- #
def build_rows(devices: list) -> list[dict]:
    rows = []
    for index, dev in enumerate(devices, 1):
        rows.append({
            "n": index,
            "name": dev.get("name", ""),
            "id": dev.get("id", ""),
            "local_key": dev.get("local_key", ""),
            "category": dev.get("category", ""),
            "category_name": dev.get("category_name", ""),
            "product_id": dev.get("product_id", ""),
            "product_name": dev.get("product_name", ""),
            "model": dev.get("model", ""),
            "uuid": dev.get("uuid", ""),
            "mac": dev.get("mac", ""),
            "sn": dev.get("sn", ""),
            "ip": dev.get("ip", ""),
            "online": "online" if dev.get("online") else "offline",
            "sub": "yes" if dev.get("sub") else "",
            "gateway_id": dev.get("gateway_id", ""),
            "node_id": dev.get("node_id", ""),
            "uid": dev.get("uid", ""),
            "owner_id": dev.get("owner_id", ""),
            "asset_id": dev.get("asset_id", ""),
            "time_zone": dev.get("time_zone", ""),
            "create_time": _fmt_ts(dev.get("create_time")),
            "active_time": _fmt_ts(dev.get("active_time")),
            "update_time": _fmt_ts(dev.get("update_time")),
        })
    return rows


def sorted_devices(store: dict) -> list:
    def key(item):
        dev_id, dev = item
        return (str(dev.get("name") or "").lower(), dev_id)
    return [dev for _, dev in sorted(store.items(), key=key)]


def write_csv(rows: list, path: Path, delimiter: str = ";") -> None:
    # utf-8-sig — чтобы Excel правильно открыл русский текст
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle, delimiter=delimiter)
        writer.writerow([title for _, title in COLUMNS])
        for row in rows:
            writer.writerow([row.get(key, "") for key, _ in COLUMNS])


def write_json(payload: dict, path: Path) -> None:
    with path.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)


def stamp() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M%S")


def write_outputs(devices: list, out_dir: Path, meta: dict,
                  specs: dict | None = None, delimiter: str = ";") -> tuple[Path, Path, Path | None]:
    out_dir.mkdir(parents=True, exist_ok=True)
    moment = stamp()
    csv_path = out_dir / f"tuya_devices_{moment}.csv"
    json_path = out_dir / f"tuya_devices_{moment}.json"

    write_csv(build_rows(devices), csv_path, delimiter)
    payload = dict(meta)
    payload["exported_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
    payload["total"] = len(devices)
    payload["devices"] = devices
    if specs is not None:
        payload["specifications"] = specs
    write_json(payload, json_path)

    specs_path = None
    if specs is not None:
        specs_path = out_dir / f"tuya_specs_{moment}.json"
        write_json(specs, specs_path)
    return csv_path, json_path, specs_path


# --------------------------------------------------------------------------- #
#  Конфиг и интерактивный режим
# --------------------------------------------------------------------------- #
def load_config(path: Path) -> dict:
    try:
        # utf-8-sig — на случай, если файл сохранён «Блокнотом»/PowerShell с BOM
        with path.open("r", encoding="utf-8-sig") as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_config(path: Path, config: dict) -> None:
    data = {k: v for k, v in config.items() if v}
    try:
        with path.open("w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2)
        print(f"  • ключи сохранены в {path} (файл содержит секрет — не публикуйте его)")
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
    except OSError as exc:
        print(f"  ! не удалось сохранить конфиг: {exc}")


def ask(prompt: str, default: str = "", secret: bool = False) -> str:
    suffix = f" [{default}]" if default else ""
    while True:
        try:
            value = (getpass.getpass(f"{prompt}{suffix}: ")
                     if secret else input(f"{prompt}{suffix}: "))
        except (EOFError, KeyboardInterrupt):
            print("\nОтменено.")
            raise SystemExit(1)
        value = value.strip()
        if value:
            return value
        if default:
            return default
        print("  Нужно ввести значение.")


def resolve_region(value: str) -> str:
    value = (value or "auto").strip().lower()
    aliases = {"auto": "auto", "cn": "cn", "china": "cn", "us": "us", "az": "us",
               "us-e": "us-e", "ue": "us-e", "eu": "eu", "eu-w": "eu-w", "we": "eu-w",
               "in": "in", "sg": "sg"}
    if value not in aliases:
        raise SystemExit(
            "Неизвестный регион: {0}. Допустимо: auto, {1}".format(
                value, ", ".join(REGIONS))
        )
    return aliases[value]


# --------------------------------------------------------------------------- #
#  Демо-режим (проверка формата файлов без ключей)
# --------------------------------------------------------------------------- #
def run_demo(out_dir: Path, delimiter: str) -> int:
    now = int(time.time())
    demo = [
        {"id": "bf1234567890abcdef", "name": "Лампа в спальне", "local_key": "a1b2c3d4e5f6a7b8",
         "category": "dj", "category_name": "Light Source", "product_id": "p1234567",
         "product_name": "Smart Bulb", "model": "LE7", "uuid": "38042025cc50e325",
         "mac": "dc:4f:22:11:22:33", "sn": "SN0001", "ip": "192.168.1.35",
         "online": True, "sub": False, "uid": "ay157306265457305uJZQ",
         "owner_id": "3125001", "asset_id": "", "time_zone": "+03:00",
         "create_time": now - 86400 * 30, "active_time": now - 86400 * 30,
         "update_time": now - 600},
        {"id": "eb9876543210fedcba", "name": "Розетка (кухня)", "local_key": "9f8e7d6c5b4a3928",
         "category": "cz", "category_name": "Socket", "product_id": "p7654321",
         "product_name": "Smart Plug", "model": "PLUG-1", "uuid": "38042025cc50e000",
         "mac": "dc:4f:22:11:22:44", "sn": "SN0002", "ip": "192.168.1.36",
         "online": False, "sub": True, "gateway_id": "gw00000000000001",
         "node_id": "node-07", "uid": "ay157306265457305uJZQ",
         "owner_id": "3125001", "time_zone": "+03:00",
         "create_time": now - 86400 * 120, "active_time": now - 86400 * 120,
         "update_time": now - 3600},
    ]
    meta = {"demo": True, "region": "eu", "host": REGIONS["eu"][0], "uid": demo[0]["uid"]}
    csv_path, json_path, _ = write_outputs(demo, out_dir, meta, delimiter=delimiter)
    print(f"Демо-файлы созданы:\n  {csv_path}\n  {json_path}")
    return 0


# --------------------------------------------------------------------------- #
#  main
# --------------------------------------------------------------------------- #
def run_diagnose(client: TuyaClient) -> int:
    """Печатает состояние проекта во всех Data Center'ах и советует, что запускать."""
    print("Проверяю проект во всех Data Center'ах…\n")
    results = client.scan_regions(verbose=True)
    print()

    ok = [r for r in results if r["status"] == "ok"]
    permission = [r for r in results if r["status"] == "permission"]
    suspended = [r for r in results if r["status"] == "suspended"]

    if ok:
        best = ok[0]
        print(f"Рабочий Data Center: {best['title']} (--region {best['key']})")
        print(f"Запускайте: python tuya_export.py --region {best['key']}")
        return 0
    if permission:
        best = permission[0]
        print(f"Ключи рабочие, регион: {best['title']} (--region {best['key']}).")
        print("Но API не включён (1106): iot.tuya.com → Cloud → проект → Service API →")
        print("включите Smart Home Basic Service, затем привяжите аккаунт (Devices → Link App Account).")
        return 1
    if suspended:
        print("Проект нигде не активен: во всех Data Center ответ 28841107 «data center is suspended».")
        print("\nЧто сделать:")
        print("  1. На iot.tuya.com переключите Data Center в правом верхнем углу на регион,")
        print("     где зарегистрирован аккаунт приложения (для России обычно Central Europe).")
        print("  2. В этом регионе создайте проект (или откройте существующий).")
        print("  3. Cloud → проект → Service API: включите Smart Home Basic Service.")
        print("  4. Devices → Link App Account: привяжите аккаунт (QR из приложения).")
        print("  5. Повторите: python tuya_export.py --diagnose")
        return 1
    print("Ни один Data Center не ответил. Проверьте интернет и Access ID / Access Secret.")
    return 1


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        prog="tuya_export.py",
        description="Выгрузка устройств проекта Tuya IoT (Device ID, Local Key и др.) в CSV/JSON.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""Примеры:
  python tuya_export.py
  python tuya_export.py --region eu --out C:\\temp\\tuya
  python tuya_export.py --client-id XXX --client-secret YYY --uid ay1573...
  python tuya_export.py --demo            # посмотреть формат файлов без ключей
""")
    parser.add_argument("--client-id", default=os.environ.get("TUYA_CLIENT_ID"),
                        help="Access ID проекта (или переменная окружения TUYA_CLIENT_ID)")
    parser.add_argument("--client-secret", default=os.environ.get("TUYA_CLIENT_SECRET"),
                        help="Access Secret проекта (или TUYA_CLIENT_SECRET)")
    parser.add_argument("--region", default=os.environ.get("TUYA_REGION", ""),
                        help="Data Center: auto|cn|us|us-e|eu|eu-w|in|sg (по умолчанию auto)")
    parser.add_argument("--uid", default="", help="UID пользователя Tuya (обычно определяется сам)")
    parser.add_argument("--out", default=".", help="Папка для файлов результата (по умолчанию текущая)")
    parser.add_argument("--config", default="", help="Путь к config.json (по умолчанию рядом со скриптом)")
    parser.add_argument("--no-config-save", action="store_true",
                        help="Не сохранять введённые ключи в config.json")
    parser.add_argument("--save-config", action="store_true",
                        help="Сохранить ключи в config.json без вопроса (например, при запуске из bat)")
    parser.add_argument("--delimiter", default=";", help="Разделитель CSV (по умолчанию ';' для Excel)")
    parser.add_argument("--no-details", action="store_true",
                        help="Не запрашивать карточку каждого устройства (быстрее, но local_key может быть пустым)")
    parser.add_argument("--no-factory-info", action="store_true",
                        help="Не запрашивать MAC/UUID/SN (factory-infos)")
    parser.add_argument("--specs", action="store_true", help="Выгрузить спецификации DP в отдельный JSON")
    parser.add_argument("--device-ids", default="",
                        help="Только указанные ID через запятую (фильтр по результату)")
    parser.add_argument("--delay", type=float, default=0.15,
                        help="Пауза между запросами, сек (по умолчанию 0.15)")
    parser.add_argument("--timeout", type=int, default=25, help="Таймаут запроса, сек")
    parser.add_argument("--debug", action="store_true", help="Печатать каждый HTTP-запрос")
    parser.add_argument("--demo", action="store_true", help="Создать демо-файлы без обращения к Tuya")
    parser.add_argument("--diagnose", action="store_true",
                        help="Только проверить все Data Center'ы и показать, где проект активен")
    parser.add_argument("--version", action="version", version=f"%(prog)s {VERSION}")
    return parser.parse_args(argv)


def main(argv=None) -> int:
    _init_stdout()
    args = parse_args(argv)

    script_dir = Path(__file__).resolve().parent
    out_dir = Path(args.out).expanduser().resolve()
    config_path = Path(args.config).expanduser() if args.config else script_dir / "config.json"

    if args.demo:
        return run_demo(out_dir, args.delimiter)

    config = load_config(config_path)
    asked_something = False

    client_id = args.client_id or config.get("client_id") or ""
    secret = args.client_secret or config.get("client_secret") or ""
    region = args.region or config.get("region") or "auto"
    uid = args.uid or config.get("uid") or ""

    print("Tuya IoT export — выгрузка устройств проекта\n")
    if not client_id:
        print("Ключи не найдены. Их можно взять на iot.tuya.com → Cloud → ваш проект → Overview.")
        print("(Access ID / Access Secret; там же указан Data Center.)\n")
        client_id = ask("Access ID (client_id)")
        asked_something = True
    if not secret:
        secret = ask("Access Secret (client_secret)", secret=True)
        asked_something = True

    region = resolve_region(region)
    client = TuyaClient(client_id, secret, region=region, timeout=args.timeout,
                        delay=args.delay, debug=args.debug)

    if args.diagnose:
        return run_diagnose(client)

    if region == "auto":
        print("Определяю регион (Data Center)…")
        try:
            key, host = client.detect_region()
        except TuyaError as exc:
            print("\nНе удалось определить Data Center.")
            print(exc.human())
            return 2
        print(f"  • регион: {key} — {REGIONS[key][1]} ({host})")

    try:
        client.get_token()
    except TuyaError as exc:
        print("\nНе удалось авторизоваться.")
        print(exc.human())
        return 2

    print(f"  • проект: {client_id}")
    print(f"  • UID пользователя: {client.token_uid or uid or 'неизвестен'}\n")

    try:
        print("Собираю список устройств…")
        try:
            store, problems = collect_devices(client, uid or client.token_uid)
        except TuyaError as exc:
            # Регион мог сохраниться в config.json раньше и оказаться неверным —
            # в этом случае ищем рабочий Data Center заново (если регион не задан вручную).
            if exc.code == 28841107 and not args.region:
                print("  ! Сохранённый Data Center не подошёл — ищу рабочий заново…")
                key, host = client.detect_region()
                print(f"  • регион: {key} — {REGIONS[key][1]} ({host})")
                store, problems = collect_devices(client, uid or client.token_uid)
            else:
                raise

        if args.device_ids:
            wanted = {d.strip() for d in args.device_ids.split(",") if d.strip()}
            store = {k: v for k, v in store.items() if k in wanted}
            print(f"  • фильтр --device-ids: осталось {len(store)}")

        details_errors = []
        if not args.no_details:
            print("Догружаю карточки устройств…")
            details_errors = enrich_details(client, store)

        if not args.no_factory_info:
            enrich_factory(client, store)

        devices = sorted_devices(store)
        if not devices:
            print("\nУстройств не найдено.")
            if problems:
                print("Ответы API:")
                for line in problems:
                    print("  " + line)
            print("\nПроверьте: 1) аккаунт приложения привязан к проекту (Devices → Link App Account);"
                  "\n            2) в проекте есть устройства; 3) включены нужные API (Service API).")
            return 3

        specs = None
        if args.specs:
            print("Запрашиваю спецификации DP…")
            specs, spec_errors = fetch_specs(client, store)
            if spec_errors:
                print(f"  ! часть спецификаций недоступна ({len(spec_errors)} шт.)")

        meta = {
            "generator": f"tuya_export.py {VERSION}",
            "region": client.region,
            "host": client.host,
            "uid": client.token_uid or uid,
        }
        csv_path, json_path, specs_path = write_outputs(devices, out_dir, meta, specs,
                                                        delimiter=args.delimiter)

        online = sum(1 for d in devices if d.get("online"))
        with_key = sum(1 for d in devices if d.get("local_key"))

        print("\nГотово.")
        print(f"  Всего устройств : {len(devices)} (в сети: {online})")
        print(f"  С local_key     : {with_key}")
        print(f"  CSV : {csv_path}")
        print(f"  JSON: {json_path}")
        if specs_path:
            print(f"  DP  : {specs_path}")
        if with_key < len(devices):
            print("\n  ! У части устройств нет local_key (бывает у чужих/непривязанных устройств).")
        if details_errors:
            print(f"\n  ! Карточки не получены для {len(details_errors)} устройств:")
            for line in details_errors[:5]:
                print(f"    - {line}")
        if problems:
            print("\n  ! Замечания по источникам данных:")
            for line in problems:
                print(f"    - {line}")

        keys_to_save = {"client_id": client_id, "client_secret": secret,
                        "region": client.region, "uid": meta["uid"]}
        if not args.no_config_save:
            if args.save_config:
                save_config(config_path, keys_to_save)
            elif asked_something:
                answer = input("\nСохранить ключи в config.json для следующих запусков? [Y/n]: ")
                if answer.strip().lower() in ("", "y", "yes", "д", "да"):
                    save_config(config_path, keys_to_save)
        return 0
    except TuyaError as exc:
        print("\nВыгрузка не удалась.")
        print(exc.human())
        return 2
    except KeyboardInterrupt:
        print("\nПрервано пользователем.")
        return 130


if __name__ == "__main__":
    sys.exit(main())
