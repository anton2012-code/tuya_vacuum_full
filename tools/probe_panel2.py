"""List HA sidebar panels the correct way (frontend component registry)."""
import json
import os
import urllib.error
import urllib.parse
import urllib.request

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


tok = token()

# 1) The custom panel URL itself must respond
for url in ("/tuya_vacuum", "/tuya_vacuum/"):
    try:
        rq = urllib.request.Request(HA + url, headers={"Authorization": "Bearer " + tok})
        with urllib.request.urlopen(rq, timeout=30) as resp:
            body = resp.read()
        print(f"{url}: HTTP {resp.status}, {len(body)} bytes")
    except urllib.error.HTTPError as e:
        print(f"{url}: HTTP {e.code}")

# 2) Static assets
for url in ("/tuya_vacuum_full_static/index.html",):
    try:
        rq = urllib.request.Request(HA + url, headers={"Authorization": "Bearer " + tok})
        with urllib.request.urlopen(rq, timeout=30) as resp:
            body = resp.read()
        print(f"{url}: HTTP {resp.status}, {len(body)} bytes, "
              f"has_title={'Tuvio Vacuum' in body.decode('utf-8', 'replace')}")
    except urllib.error.HTTPError as e:
        print(f"{url}: HTTP {e.code}")

# 3) Frontend's own panel listing endpoint
try:
    rq = urllib.request.Request(HA + "/api/frontend/panels",
                                headers={"Authorization": "Bearer " + tok})
    with urllib.request.urlopen(rq, timeout=30) as resp:
        print("\n/api/frontend/panels:", json.dumps(json.loads(resp.read()), ensure_ascii=False)[:600])
except urllib.error.HTTPError as e:
    print("\n/api/frontend/panels: HTTP", e.code)
