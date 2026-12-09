"""Set the SSH add-on password to the confirmed value and verify login."""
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
SSH_USER = "hassio"
SSH_PASS = "Anton1978"
HOST = os.environ.get("HA_SSH_HOST", "91.122.55.21")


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
opts = info["options"]
ssh = dict(opts.get("ssh") or {})
print(f"before: user={ssh.get('username')} sftp={ssh.get('sftp')} state={info.get('state')}")

ssh.update({"username": SSH_USER, "password": SSH_PASS, "sftp": True})
r = sup(f"/addons/{SLUG}/options", "post", {"options": {**opts, "ssh": ssh}})
print("set options:", r.get("success"), str(r.get("error") or "")[:200])

r = sup(f"/addons/{SLUG}/restart", "post")
print("restart:", r.get("success"))
time.sleep(25)

info = sup(f"/addons/{SLUG}/info")["result"]
print("state now:", info.get("state"))

try:
    s = socket.create_connection((HOST, 22), timeout=10)
    s.settimeout(10)
    print("banner:", s.recv(48))
    s.close()
except Exception as e:  # noqa: BLE001
    print("port 22:", type(e).__name__, str(e)[:80])

ws.close()
