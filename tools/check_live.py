"""Live verification of tuya_vacuum_full — corrected checks.

Fixes two earlier mistakes in the checker itself:
  * services come back as a flat dict {name: meta}, not {"services": {...}}
  * there is no `lovelace/panels` websocket command; the panel is verified by
    requesting its URL and its static assets.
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


tok = token()
ws = create_connection(HA.replace("http", "ws") + "/api/websocket", timeout=120)
ws.recv()
ws.send(json.dumps({"type": "auth", "access_token": tok}))
ws.recv()
n = 0


def cmd(**kw):
    global n
    n += 1
    kw["id"] = n
    ws.send(json.dumps(kw))
    while True:
        m = json.loads(ws.recv())
        if m.get("id") == n:
            return m


def http_get(path):
    rq = urllib.request.Request(HA + path, headers={"Authorization": "Bearer " + tok})
    try:
        with urllib.request.urlopen(rq, timeout=30) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as e:
        return e.code, b""


report(True, "HA login")

for s in cmd(type="get_states").get("result") or []:
    if s["entity_id"] == "update.tuya_vacuum_full":
        report(s["attributes"].get("installed_version") == s["attributes"].get("latest_version"),
               "Marketplace version in sync",
               f"{s['attributes'].get('installed_version')}")

entries = [e for e in (cmd(type="config_entries/get").get("result") or [])
           if e.get("domain") == "tuya_vacuum_full"]
report(len(entries) == 1 and entries[0].get("state") == "loaded",
       "config entry loaded", str([e.get("state") for e in entries]))

states = {s["entity_id"]: s for s in (cmd(type="get_states").get("result") or [])}

pos_id = next((k for k in states if "position" in k and "tuya_vacuum" in k), None)
if pos_id:
    p = states[pos_id]
    a = p.get("attributes", {})
    report(p["state"] not in ("unknown", "unavailable"), f"{pos_id} value", p["state"])
    report(a.get("source") == "command_trans", "pose from command_trans",
           f"x={a.get('x')} y={a.get('y')}")

cam_id = next((k for k in states if k.startswith("camera.tuya_vacuum")), None)
report(cam_id is not None, "camera entity present", cam_id or "")

svcs = cmd(type="get_services").get("result") or {}
tv = svcs.get("tuya_vacuum_full") or {}
expected = {"start_clean", "stop_clean", "pause_clean", "resume_clean", "locate", "send_command"}
found = set(tv) - {"fields"} if "fields" in tv else set(tv)
report(expected <= found, "all services registered", str(sorted(found)))

code, _ = http_get("/tuya_vacuum")
report(code == 200, "sidebar panel URL responds", f"HTTP {code}")
code, body = http_get("/tuya_vacuum_full_static/index.html")
report(code == 200 and b"Tuvio Vacuum" in body, "panel asset served",
       f"HTTP {code}, {len(body)}B")

hits = [i for i in (cmd(type="system_log/list").get("result") or [])
        if "tuya_vacuum_full" in json.dumps(i, ensure_ascii=False)
        and i.get("level") in ("ERROR", "WARNING")]
print(f"\nrecent integration errors/warnings: {len(hits)}")
for i in hits[-8:]:
    print(f"  [{i.get('level')}] {(i.get('message') or [''])[0][:160]}")

ws.close()
print("\nRESULT:", "ALL CHECKS PASSED" if ok else "SOME CHECKS FAILED")
sys.exit(0 if ok else 1)
