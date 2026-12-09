"""Probe why the sidebar panel is not registered.

Reads the frontend panel registry (lovelace/panels) and the panel_custom
entries, plus any errors emitted while registering.
"""
import json
import os
import urllib.parse
import urllib.request

from websocket import create_connection

HA = os.environ["HA_URL"].rstrip("/")
CID = HA + "/"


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


ws = create_connection(HA.replace("http", "ws") + "/api/websocket", timeout=120)
ws.recv()
ws.send(json.dumps({"type": "auth", "access_token": token()}))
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


print("=== lovelace/panels ===")
r = cmd(type="lovelace/panels")
print(json.dumps(r, ensure_ascii=False)[:800])

print("\n=== panel_custom config entries ===")
for e in cmd(type="config_entries/get").get("result") or []:
    if e.get("domain") == "panel_custom":
        print(" ", e.get("title"), e.get("entry_id"))

print("\n=== frontend runtime data (panels dict) ===")
# HA exposes the panel list through the frontend's manifest endpoint
try:
    rq = urllib.request.Request(HA + "/api/config/config_entries/entry",
                                headers={"Authorization": "Bearer " + token()})
    with urllib.request.urlopen(rq, timeout=30) as resp:
        print("  config_entries API:", resp.status)
except Exception as e:  # noqa: BLE001
    print(" ", e)

print("\n=== logs mentioning panel ===")
hits = [i for i in (cmd(type="system_log/list").get("result") or [])
        if "tuya_vacuum" in json.dumps(i, ensure_ascii=False)]
for i in hits[-10:]:
    print(f"  [{i.get('level')}] {(i.get('message') or [''])[0][:200]}")

ws.close()
