"""Анализ перехваченного трафика SmartLife из mitmproxy (.flows).

Ищет запросы, связанные с картой пылесоса, и выводит URL, параметры и тела.

Использование:
    python tools/analyze_flows.py captures/smartlife.flows

Требует: pip install mitmproxy
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

KEYWORDS = (
    "map", "sweep", "vacuum", "robot", "clean", "path", "realtime",
    "file", "download", "history", "record", "bin", "tile", "area", "room",
)

SKIP_HOSTS = (
    "googlesyndication", "google-analytics", "doubleclick", "facebook",
    "app-measurement", "crashlytics", "umeng", "gstatic", "fonts.",
    "cdn.jsdelivr", "apple.com", "android.clients",
)


def load(path: Path):
    try:
        from mitmproxy.io import FlowReader  # type: ignore
    except ImportError:
        print("Нужен mitmproxy: pip install mitmproxy")
        sys.exit(2)
    with path.open("rb") as fh:
        yield from FlowReader(fh)


def interesting(url: str, body: bytes) -> bool:
    low = url.lower()
    if any(s in low for s in SKIP_HOSTS):
        return False
    if any(k in low for k in KEYWORDS):
        return True
    if body:
        try:
            txt = body[:4000].decode("utf-8", "replace").lower()
        except Exception:  # noqa: BLE001
            return False
        return any(k in txt for k in ("map_url", "mapid", "map_id", "sweeper", "clean_record"))
    return False


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    path = Path(sys.argv[1])
    if not path.exists():
        print(f"Файл не найден: {path}")
        return 2

    hits = 0
    total = 0
    hosts: dict[str, int] = {}

    for flow in load(path):
        total += 1
        req = getattr(flow, "request", None)
        if req is None:
            continue
        url = req.pretty_url
        body = req.get_content() or b""
        host = (req.host or "").split(":")[0]
        hosts[host] = hosts.get(host, 0) + 1

        if not interesting(url, body):
            continue
        hits += 1
        resp = getattr(flow, "response", None)
        rbody = b""
        if resp is not None:
            try:
                rbody = resp.get_content() or b""
            except Exception:  # noqa: BLE001
                rbody = b""

        print("=" * 100)
        print(f"{req.method} {url}")
        print(f"  host: {host}  status: {getattr(resp, 'status_code', '?')}  "
              f"req: {len(body)}B  resp: {len(rbody)}B")
        if body and len(body) < 1500:
            print(f"  REQ BODY: {body[:1500]!r}")
        if rbody:
            snippet = rbody[:1200]
            print(f"  RESP: {snippet!r}")
            if len(rbody) > 1200:
                print(f"  ... (всего {len(rbody)} байт)")

    print("\n" + "=" * 100)
    print(f"Всего запросов: {total}, релевантных: {hits}")
    print("\nТоп хостов:")
    for h, n in sorted(hosts.items(), key=lambda kv: -kv[1])[:15]:
        print(f"  {n:5}  {h}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
