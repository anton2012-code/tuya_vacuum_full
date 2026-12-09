"""Set SSH options without sftp (which crashes this add-on version) and test login."""
import json
import os
import socket
import time
import urllib.parse
import urllib.request

from websocket import create_connection

HA = os.environ["HA_URL"].rstrip("/")
CID = HA + "/"
SLUG = "a0d7b954_ssh"
HOST = "91.122.55.21"
SSH_USER = "hassio"
SSH_PASS = "Anton1978"


def _post(url, body, ctype):
    r = urllib.request.Request(url, body, {"Content-Type": ctype}, method="POST")
    with urllib.request.urlopen(r, timeout=60) as x:
        return json.loads(x.read())


def token():
    f = _post(HA + "/auth/login_flow", json.dumps(
        {"client_id": CID, "handler": ["homeassistant", None], "redirect_uri": CID}).encode(),
        "application/json")
    s = _post(f"{HA}/auth/login_flow/{f['flow_id']}", json.dumps(
        {"client_id": CID,
         "username": os.environ.get("TV_USER", "hassio"),
         "password": os.environ.get("TV_PASS", "")}).encode(), "application/json")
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
opts = info["options"]
ssh = dict(opts.get("ssh") or {})
ssh.update({
    "username": SSH_USER,
    "password": SSH_PASS,
    "sftp": False,
    "authorized_keys": ssh.get("authorized_keys") or [],
})
r = sup(f"/addons/{SLUG}/options", "post", {"options": {**opts, "ssh": ssh}})
print("set options (sftp=False):", r.get("success"), str(r.get("error") or "")[:200])
r = sup(f"/addons/{SLUG}/start", "post")
print("start:", r.get("success"))
time.sleep(20)
info = sup(f"/addons/{SLUG}/info")["result"]
print("state:", info.get("state"))

for attempt in range(3):
    try:
        s = socket.create_connection((HOST, 22), timeout=10)
        s.settimeout(10)
        print("banner:", s.recv(40).strip())
        s.close()
        break
    except Exception as e:  # noqa: BLE001
        print("probe", attempt, type(e).__name__, str(e)[:60])
        time.sleep(5)

ws.close()
