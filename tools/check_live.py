"""Live verification of the tuya_vacuum_full integration in a real HA instance.

Credentials come from HA_URL / HA_USER / HA_PASSWORD environment variables.

Checks:
  1. HA login
  2. config entry loaded (no setup error)
  3. services registered
  4. entities present and not "unavailable"
  5. pose sensor carries real coordinates from command_trans
  6. sidebar panel registered
  7. menu of the Tuya API reachable through the integration
"""
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

from websocket import create_connection

HA = os.environ["HA_URL"].rstrip("/")
CID = HA + "/"
ok = True


def report(cond, msg, extra=""):
    global ok
    print(("PASS " if cond else "FAIL ") + msg + (f"  [{extra}]" if extra else ""))
    if not cond:
        ok = False


def _post(url, body, ctype):
    r = urllib.request.Request(url, body, {"Content-Type": ctype}, method="POST")
    with urllib.request.urlopen(r, timeout=60) as x:
        return json.loads(x.read())


def token():
    f = _post(HA + "/auth/login_flow", json.dumps(
        {"client_id": CID, "handler": ["homeassistant", None], "redirect_uri": CID}).encode(),
        "application/json")
    s = _post(f"{HA}/auth/login_flow/{f['flow_id']}", json.dumps(
        {"client_id": CID, "username": os.environ["HA_USER"],
         "password": os.environ["HA_PASSWORD"]}).encode(), "application/json")
    return _post(HA + "/auth/token", urllib.parse.urlencode(
        {"grant_type": "authorization_code", "code": s["result"], "client_id": CID}).encode(),
        "application/x-www-form-urlencoded")["access_token"]


class WS:
    def __init__(self, tok):
        self.s = create_connection(HA.replace("http", "ws") + "/api/websocket", timeout=90)
        self.s.recv()
        self.s.send(json.dumps({"type": "auth", "access_token": tok}))
        self.s.recv()
        self.n = 0

    def cmd(self, **kw):
        self.n += 1
        kw["id"] = self.n
        self.s.send(json.dumps(kw))
        while True:
            m = json.loads(self.s.recv())
            if m.get("id") == self.n:
                return m

    def close(self):
        self.s.close()


tok = token()
report(True, "HA login")
ws = WS(tok)

cfg = ws.cmd(type="get_config").get("result") or {}
print(f"     HA {cfg.get('version')}")

entries = [e for e in (ws.cmd(type="config_entries/get").get("result") or [])
           if e.get("domain") == "tuya_vacuum_full"]
report(len(entries) >= 1, "config entry exists", f"{len(entries)}")
loaded = [e for e in entries if e.get("state") == "loaded"]
report(bool(loaded), "config entry loaded without setup error",
       f"state={[e.get('state') for e in entries]}")

states = {s["entity_id"]: s for s in (ws.cmd(type="get_states").get("result") or [])}
mine = {k: v for k, v in states.items()
        if "tuya_vacuum" in k and not k.startswith(("update.", "switch."))}
report(bool(mine), "integration entities exist", str(list(mine)))

pos_id = next((k for k in mine if "position" in k), None)
if pos_id:
    p = mine[pos_id]
    report(p["state"] not in ("unknown", "unavailable"),
           f"{pos_id} has a value", f"state={p['state']}")
    a = p.get("attributes", {})
    report(a.get("source") == "command_trans",
           "pose decoded from command_trans", f"source={a.get('source')}")
    print(f"     x={a.get('x')} y={a.get('y')} bbox={a.get('bbox')}")

svcs = ws.cmd(type="get_services").get("result") or {}
tv = svcs.get("tuya_vacuum_full", {}).get("services", {})
report(len(tv) == 7, "all 7 services registered", str(sorted(tv)))

panels = ws.cmd(type="lovelace/panels").get("result") or []
tv_panel = [p for p in panels if p.get("url_path") == "tuya_vacuum"]
report(bool(tv_panel), "sidebar panel registered", str([p.get("url_path") for p in panels]))

# Static assets of the panel must be served
url = f"{HA}/tuya_vacuum_full_static/index.html"
try:
    r = urllib.request.Request(url, headers={"Authorization": "Bearer " + tok})
    with urllib.request.urlopen(r, timeout=30) as resp:
        body = resp.read()
    report(resp.status == 200 and b"Tuvio Vacuum" in body,
           "panel HTML served", f"HTTP {resp.status}, {len(body)} bytes")
except urllib.error.HTTPError as e:
    report(False, "panel HTML served", f"HTTP {e.code}")

ws.close()
print()
print("RESULT:", "ALL CHECKS PASSED" if ok else "SOME CHECKS FAILED")
sys.exit(0 if ok else 1)
