"""Check why services and panel are missing after the Marketplace update."""
import json
import os
import sys
import urllib.error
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


# installed version per Marketplace
for s in cmd(type="get_states").get("result") or []:
    if s["entity_id"] == "update.tuya_vacuum_full":
        a = s["attributes"]
        print(f"Marketplace installed={a.get('installed_version')} latest={a.get('latest_version')}")

# domains/services that exist
svcs = cmd(type="get_services").get("result") or {}
print("tuya_vacuum_full domain present:", "tuya_vacuum_full" in svcs)
if "tuya_vacuum_full" in svcs:
    print("  raw entry:", json.dumps(svcs["tuya_vacuum_full"], ensure_ascii=False)[:600])

# panel
print("panels:", [p.get("url_path") for p in (cmd(type="lovelace/panels").get("result") or [])])

# errors from this boot
r = cmd(type="system_log/list")
hits = [i for i in (r.get("result") or []) if "tuya_vacuum_full" in json.dumps(i, ensure_ascii=False)]
print(f"\nsystem_log entries for tuya_vacuum_full: {len(hits)}")
for i in hits[-12:]:
    msg = (i.get("message") or [""])[0]
    exc = (i.get("exception") or "").strip().splitlines()
    print(f"  [{i.get('level')}] {msg[:220]}")
    if exc:
        print(f"        {exc[-1][:200]}")

# entry details
entries = [e for e in (cmd(type="config_entries/get").get("result") or [])
           if e.get("domain") == "tuya_vacuum_full"]
for e in entries:
    print(f"\nentry {e['entry_id']} state={e.get('state')} "
          f"source={e.get('source')} ver={e.get('version')}")

# static panel asset reachable?
try:
    rq = urllib.request.Request(HA + "/tuya_vacuum_full_static/index.html",
                                headers={"Authorization": "Bearer " + token()})
    with urllib.request.urlopen(rq, timeout=30) as resp:
        print("\nstatic panel HTTP", resp.status, len(resp.read()), "bytes")
except urllib.error.HTTPError as e:
    print("\nstatic panel HTTP", e.code)

ws.close()
