"""Diagnose whether port 22 reaches the HA SSH add-on or another device.

Compares the host key of port 22 against what the add-on would present, and
tries the add-on's own exposed port mapping.
"""
import json
import os
import socket
import time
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


def sup(ep, method="get", data=None):
    m = {"type": "supervisor/api", "endpoint": ep, "method": method}
    if data is not None:
        m["data"] = data
    return cmd(**m)


info = sup("/addons/a0d7b954_ssh/info")["result"]
print("ssh addon:", info.get("state"), "| host_network:", info.get("host_network"),
      "| network:", info.get("network"))
print("hostname:", info.get("hostname"))

netinfo = sup("/network/info").get("result", {})
for i in netinfo.get("interfaces", []):
    if i.get("connected"):
        print("host ip:", i["interface"], (i.get("ipv4") or {}).get("address"))

print("\n--- ports on the public host ---")
import socket as _s


def grab(port, timeout=10):
    try:
        s = _s.create_connection(("91.122.55.21", port), timeout=timeout)
        s.settimeout(timeout)
        b = s.recv(80)
        s.close()
        return b
    except Exception as e:  # noqa: BLE001
        return f"<{type(e).__name__}>"


for p in (22, 2222, 22_222):
    print(f"  {p}: {grab(p)!r}")

print("\n--- try login over add-on ingress TCP? no. Try ssh on host ip via supervisor ---")
# Can the Supervisor expose the add-on on another host port?
r = sup("/addons/a0d7b954_ssh/options", "get")
print("options endpoint:", r.get("success"))

ws.close()
