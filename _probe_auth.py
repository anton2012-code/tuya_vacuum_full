"""One-off probe: test Tuya Cloud auth for the user's EU credentials."""
import hashlib, hmac, time, urllib.request, json, ssl

CLIENT_ID = "94yw8rqkrg5h8f3pngqv"
CLIENT_SECRET = "787b89da4d9a430a893fc2469ea959db"
BASE = "https://openapi.tuyaeu.com"

ctx = ssl.create_default_context()

ts = str(int(time.time() * 1000))
sign_str = f"{CLIENT_ID}{ts}"
sign = hmac.new(CLIENT_SECRET.encode(), sign_str.encode(), hashlib.sha256).hexdigest().upper()
headers = {"client_id": CLIENT_ID, "sign": sign, "t": ts, "sign_method": "HMAC-SHA256"}
url = f"{BASE}/v1.0/token?grant_type=1"
req = urllib.request.Request(url, headers=headers)
try:
    with urllib.request.urlopen(req, timeout=20, context=ctx) as r:
        body = r.read().decode()
        print("HTTP", r.status)
        print(body[:2000])
except Exception as e:
    print("ERROR:", type(e).__name__, e)
    if hasattr(e, "read"):
        print(e.read().decode()[:2000])
