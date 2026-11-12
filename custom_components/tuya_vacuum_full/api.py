"""API client for Tuya Vacuum (Full)."""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import time
from datetime import datetime, timezone
from typing import Any

import aiohttp

_LOGGER = logging.getLogger(__name__)

REGION_ENDPOINTS = {
    "EU": "https://openapi.tuyaeu.com",
    "US": "https://openapi.tuyaus.com",
    "CN": "https://openapi.tuyacn.com",
    "IN": "https://openapi.tuyain.com",
}


class TuyaVacuumApi:
    """Minimal Tuya Cloud API client for Tuvio TR04MLBB."""

    def __init__(
        self,
        client_id: str,
        client_secret: str,
        region: str = "EU",
        device_id: str | None = None,
    ) -> None:
        """Initialize the API client."""
        self.client_id = client_id
        self.client_secret = client_secret
        self.region = region.upper()
        self.device_id = device_id
        self.base_url = REGION_ENDPOINTS.get(self.region, REGION_ENDPOINTS["EU"])
        self.access_token: str | None = None
        self.refresh_token: str | None = None
        self.token_expiry: float = 0.0
        self._session: aiohttp.ClientSession | None = None

    async def _get_session(self) -> aiohttp.ClientSession:
        """Get or create an aiohttp session."""
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession()
        return self._session

    async def close(self) -> None:
        """Close the session."""
        if self._session and not self._session.closed:
            await self._session.close()

    # ------------------------------------------------------------------
    # Auth
    # ------------------------------------------------------------------
    async def async_authenticate(self) -> None:
        """Authenticate and obtain access token."""
        session = await self._get_session()
        timestamp = str(int(time.time() * 1000))
        url = f"{self.base_url}/v1.0/token?grant_type=1"
        # Tuya sign: HMAC-SHA256 of client_id + timestamp (+ access_token) with client_secret
        sign_str = f"{self.client_id}{timestamp}"
        signature = hmac.new(
            self.client_secret.encode(), sign_str.encode(), hashlib.sha256
        ).hexdigest().upper()

        headers = {
            "client_id": self.client_id,
            "sign": signature,
            "t": timestamp,
            "sign_method": "HMAC-SHA256",
        }

        try:
            async with session.get(url, headers=headers) as resp:
                data = await resp.json()
        except Exception as exc:  # pylint: disable=broad-except
            _LOGGER.error("Authentication request failed: %s", exc)
            raise

        if not data.get("success"):
            msg = data.get("msg", "unknown error")
            _LOGGER.error("Authentication failed: %s", msg)
            raise RuntimeError(f"Tuya authentication failed: {msg}")

        result = data.get("result", {})
        self.access_token = result.get("access_token")
        self.refresh_token = result.get("refresh_token")
        expires_in = result.get("expire_time", 3600)
        self.token_expiry = time.time() + expires_in - 60
        _LOGGER.debug("Authenticated with Tuya Cloud, token expires in %ss", expires_in)

    async def _ensure_token(self) -> str:
        """Ensure valid token; refresh if near expiry."""
        if self.access_token is None or time.time() >= self.token_expiry:
            if self.refresh_token:
                await self._refresh_token()
            else:
                await self.async_authenticate()
        return self.access_token or ""

    async def _refresh_token(self) -> None:
        """Refresh access token using refresh_token."""
        session = await self._get_session()
        timestamp = str(int(time.time() * 1000))
        url = f"{self.base_url}/v1.0/token/{self.refresh_token}"
        sign_str = f"{self.client_id}{timestamp}"
        signature = hmac.new(
            self.client_secret.encode(), sign_str.encode(), hashlib.sha256
        ).hexdigest().upper()
        headers = {
            "client_id": self.client_id,
            "sign": signature,
            "t": timestamp,
            "sign_method": "HMAC-SHA256",
        }
        async with session.get(url, headers=headers) as resp:
            data = await resp.json()
        if not data.get("success"):
            _LOGGER.warning("Token refresh failed, doing full auth")
            await self.async_authenticate()
            return
        result = data.get("result", {})
        self.access_token = result.get("access_token")
        self.refresh_token = result.get("refresh_token", self.refresh_token)
        expires_in = result.get("expire_time", 3600)
        self.token_expiry = time.time() + expires_in - 60

    async def _request(
        self,
        method: str,
        path: str,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Signed request to Tuya API."""
        token = await self._ensure_token()
        session = await self._get_session()
        timestamp = str(int(time.time() * 1000))

        # Build query string for signing
        query = ""
        if params:
            query = "&".join(f"{k}={v}" for k, v in params.items())

        # For signature, Tuya uses:
        # path + query + body_hash
        body_str = json.dumps(json_body, separators=(",", ":")) if json_body else ""
        body_hash = hashlib.sha256(body_str.encode()).hexdigest()
        sign_str = f"{method.upper()}\n{body_hash}\n\n{path}"
        if query:
            sign_str = f"{method.upper()}\n{body_hash}\n\n{path}?{query}"
        sign_str = f"{self.client_id}{timestamp}{sign_str}"
        signature = hmac.new(
            self.client_secret.encode(), sign_str.encode(), hashlib.sha256
        ).hexdigest().upper()

        headers = {
            "client_id": self.client_id,
            "access_token": token,
            "sign": signature,
            "t": timestamp,
            "sign_method": "HMAC-SHA256",
            "Content-Type": "application/json",
        }

        url = f"{self.base_url}{path}"
        async with session.request(
            method, url, headers=headers, params=params, json=json_body
        ) as resp:
            try:
                data = await resp.json()
            except Exception:  # pylint: disable=broad-except
                text = await resp.text()
                _LOGGER.error("Non-JSON response from %s: %s", path, text[:200])
                raise
        if not data.get("success"):
            _LOGGER.warning("API call %s failed: %s", path, data.get("msg"))
        return data

    # ------------------------------------------------------------------
    # Device status
    # ------------------------------------------------------------------
    async def get_device_status(self) -> list[dict[str, Any]]:
        """Poll /v1.0/devices/{device_id}/status."""
        data = await self._request("GET", f"/v1.0/devices/{self.device_id}/status")
        if not data.get("success"):
            raise RuntimeError(f"Device status failed: {data.get('msg')}")
        return data.get("result", [])

    # ------------------------------------------------------------------
    # Send command
    # ------------------------------------------------------------------
    async def send_command(
        self, device_id: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        """Send a command to the device.

        POST /v1.0/devices/{device_id}/commands
        """
        _LOGGER.debug("Sending command to %s: %s", device_id, payload)
        data = await self._request(
            "POST",
            f"/v1.0/devices/{device_id}/commands",
            json_body={"commands": [payload]},
        )
        if not data.get("success"):
            msg = data.get("msg", "unknown error")
            _LOGGER.error("Command failed for %s: %s", device_id, msg)
            raise RuntimeError(f"Command failed: {msg}")
        return data.get("result", {})

    # ------------------------------------------------------------------
    # Map list / download
    # ------------------------------------------------------------------
    async def get_map_list(
        self, start_time: int | None = None, end_time: int | None = None
    ) -> list[dict[str, Any]]:
        """Get historic map list (file_type=collect_recode)."""
        if start_time is None:
            start_time = int((time.time() - 30 * 86400) * 1000)
        if end_time is None:
            end_time = int(time.time() * 1000)

        params = {
            "device_id": self.device_id,
            "file_type": "collect_recode",
            "start_time": start_time,
            "end_time": end_time,
        }
        data = await self._request("GET", "/v2.0/cloud/thing/log", params=params)
        if not data.get("success"):
            _LOGGER.warning("Map list request failed: %s", data.get("msg"))
            return []
        result = data.get("result", {})
        logs = result.get("logs", []) if isinstance(result, dict) else result
        _LOGGER.info("Found %d historic maps", len(logs))
        return logs

    async def get_map_image(self, map_url: str) -> bytes:
        """Download raw map bytes from a URL."""
        session = await self._get_session()
        _LOGGER.debug("Downloading map: %s", map_url)
        async with session.get(map_url) as resp:
            resp.raise_for_status()
            return await resp.read()

    # ------------------------------------------------------------------
    # LZ4 tolerant decoding (same algorithm as original component)
    # ------------------------------------------------------------------
    @staticmethod
    def lz4_decompress_tolerant(data: bytes) -> bytes:
        """Tolerant LZ4 block decompressor.

        Accepts slightly malformed streams that the vacuum writes.
        """
        output = bytearray()
        i = 0
        n = len(data)
        while i < n:
            token = data[i]
            i += 1
            literal_len = token >> 4
            if literal_len == 15:
                while True:
                    if i >= n:
                        return bytes(output)
                    b = data[i]
                    i += 1
                    literal_len += b
                    if b != 255:
                        break
            if i + literal_len > n:
                output += data[i:]
                return bytes(output)
            output += data[i : i + literal_len]
            i += literal_len

            if i >= n:
                break

            if i + 2 > n:
                return bytes(output)
            offset = data[i] | (data[i + 1] << 8)
            i += 2
            if offset == 0:
                continue
            match_len = token & 0x0F
            if match_len == 15:
                while True:
                    if i >= n:
                        return bytes(output)
                    b = data[i]
                    i += 1
                    match_len += b
                    if b != 255:
                        break
            match_len += 4
            pos = len(output) - offset
            if pos < 0 or offset > len(output):
                _LOGGER.warning("LZ4: invalid offset %d, skipping rest", offset)
                break
            for _ in range(match_len):
                output.append(output[pos])
                pos += 1
        return bytes(output)


# ----------------------------------------------------------------------
# Metadata parsing helper
# ----------------------------------------------------------------------
def parse_map_metadata(log_entry: dict[str, Any]) -> dict[str, Any]:
    """Extract record_id, timestamp, rooms, origin and charger from a log entry."""
    meta: dict[str, Any] = {
        "record_id": log_entry.get("record_id") or log_entry.get("fileId"),
        "timestamp": log_entry.get("time") or log_entry.get("create_time"),
        "rooms": log_entry.get("rooms", []),
        "origin": log_entry.get("origin", {"x": 0, "y": 0}),
        "charger": log_entry.get("charger", {"x": 0, "y": 0}),
    }
    # Try parsing extra JSON payload
    try:
        extra = json.loads(log_entry.get("ext_info", "{}"))
        meta.update({k: v for k, v in extra.items() if k not in meta})
    except (json.JSONDecodeError, TypeError):
        pass
    if isinstance(meta["timestamp"], (int, float)):
        meta["timestamp_iso"] = datetime.fromtimestamp(
            meta["timestamp"] / 1000, tz=timezone.utc
        ).isoformat()
    return meta