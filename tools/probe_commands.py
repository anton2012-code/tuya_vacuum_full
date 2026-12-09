"""Find which DP codes the device actually accepts for control.

Uses the documented `functions` schema from the Tuya cloud and tries the
plausible command shapes, reporting what the device accepts.
"""
import asyncio
import json
import os
import sys

sys.path.insert(0, "custom_components/tuya_vacuum_full")
from api import TuyaVacuumApi  # noqa: E402


async def main() -> int:
    api = TuyaVacuumApi(os.environ["TUYA_CLIENT_ID"], os.environ["TUYA_CLIENT_SECRET"],
                        "eu", os.environ["TUYA_DEVICE_ID"])
    try:
        await api.async_authenticate()

        spec = await api._request("GET", f"/v1.2/iot-03/devices/{api.device_id}/specification")
        res = spec.get("result") or {}
        print("=== writable functions (code: type values) ===")
        for f in res.get("functions", []):
            print(f"  {f['code']:24} {f['type']:8} {f['values'][:70]}")

        status = await api.get_device_status()
        dps = {d["code"]: d["value"] for d in status}
        print(f"\ncurrent status={dps.get('status')} power_go={dps.get('power_go')} "
              f"pause={dps.get('pause')} mode={dps.get('mode')}")

        async def try_cmd(code, value):
            r = await api._request("POST", f"/v1.0/devices/{api.device_id}/commands",
                                   json_body={"commands": [{"code": code, "value": value}]})
            ok = r.get("success")
            print(f"  {code}={value!r:12} -> {ok} {r.get('msg') or ''}")
            return ok

        print("\n=== probing control DPs ===")
        # pause/resume: documented DPs are `pause` (bool) and `break_clean`
        await try_cmd("pause", True)
        await asyncio.sleep(2)
        await try_cmd("pause", False)
        await asyncio.sleep(2)
        # seek = locate
        await try_cmd("seek", True)
        await asyncio.sleep(2)
        await try_cmd("seek", False)
        # switch_charge = return to dock
        await try_cmd("switch_charge", False)  # cancel, harmless when already docked

        status = await api.get_device_status()
        dps2 = {d["code"]: d["value"] for d in status}
        print(f"\nafter: status={dps2.get('status')} power_go={dps2.get('power_go')} "
              f"pause={dps2.get('pause')}")
        return 0
    finally:
        await api.close()


raise SystemExit(asyncio.run(main()))
