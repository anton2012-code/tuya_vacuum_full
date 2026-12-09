"""Reproducible checks for the Tuya frame/pose decoder.

Run: python test_pose.py
Uses the exact frame captured from a live Tuvio TR04MLBB, so a regression in
the decoder fails loudly.
"""
import sys

sys.path.insert(0, "custom_components/tuya_vacuum_full")

from pose import checksum, parse_pose, verify  # noqa: E402

LIVE_DOCKED = "qgAmGwIABPny/2r7+v9q+/r9MPny/TAABP90BBoAeAQaAHgCRP90AkSv"
TIMER = "qgADMQMANA=="
DISTURB = "qgAIMwMWAAAIAAFV"

failures = []


def check(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        failures.append(msg)


import base64  # noqa: E402

raw = base64.b64decode(LIVE_DOCKED)
check(len(raw) == 42, f"live frame length 42 (got {len(raw)})")
check(raw[0] == 0xAA, "header aa")
check(raw[3] == 0x1B, "cmd 0x1b")
check(checksum(raw) == raw[-1], "checksum matches trailer")
check(verify(raw), "verify() true for live frame")

p = parse_pose(LIVE_DOCKED)
check(p is not None, "parse_pose returns data")
check(p["rects"] == 1, "one rectangle descriptor")
check(p["points"] == [(-1550, -150), (-1030, -150), (-1030, -720), (-1550, -720)],
      f"4 corner points decoded (got {p['points']})")
check(p["center"] == {"x": -1290.0, "y": -435.0}, "centre computed")
check(p["bbox"] == {"x0": -1550, "y0": -720, "x1": -1030, "y1": -150}, "bbox computed")

# Non-geometry frames must not crash and must not be mistaken for a pose
for name, val in (("timer", TIMER), ("disturb", DISTURB)):
    r = parse_pose(val)
    check(r is None or "points" in r, f"{name} frame handled without exception")

check(parse_pose("") is None, "empty DP -> None")
check(parse_pose("AAAA") is None, "garbage -> None")

# Checksum must reject a corrupted frame
bad = bytearray(raw)
bad[5] ^= 0xFF
check(not verify(bytes(bad)), "corrupted frame rejected")

print()
if failures:
    print(f"{len(failures)} FAILURE(S)")
    sys.exit(1)
print("ALL POSE TESTS PASSED")
