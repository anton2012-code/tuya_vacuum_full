"""Read SSH add-on logs and state after the password change."""
import json
import os
import time
import urllib.parse
import urllib.request

from websocket import create_connection

HA = os.environ["HA_URL"].rstrip("/")
CID = HA + "/"
SLUG = "a0d7b954_ssh"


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


def sup(ep, method="get", data=None):
    m = {"type": "supervisor/api", "endpoint": ep, "method": method}
    if data is not None:
        m["data"] = data
    return cmd(**m)


info = sup(f"/addons/{SLUG}/info")["result"]
print("state:", info.get("state"), "| version:", info.get("version"))
opts = info.get("options") or {}
ssh = opts.get("ssh") or {}
print("options.ssh:", {k: v for k, v in ssh.items() if k != "password"})

# add-on logs via supervisor
r = sup(f"/addons/{SLUG}/logs")
print("\n--- /addons/{slug}/logs ---")
print(json.dumps(r, ensure_ascii=False)[:1500])

# Try the logs endpoint with follow=false
r = sup(f"/addons/{SLUG}/logs?lines=60")
res = r.get("result")
if isinstance(res, dict):
    res = res.get("logs")
print("\n--- logs result ---")
print((res if isinstance(res, str) else json.dumps(res, ensure_ascii=False))[:3000])

ws.close()
