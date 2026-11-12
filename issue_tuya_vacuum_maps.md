# Issue text for jaidenlabelle/tuya-vacuum-maps

**Title:** Can't add my vacuum — "Unknown error occurred." (Tuvio TR04MLBB, realtime-map returns empty list)

---

Hi! Thanks for making this integration. I'm pretty new to Home Assistant and Python, so
sorry if I got something wrong. I can't add my vacuum, it always says "Unknown error
occurred." and I don't know why. I hope the info below helps.

## What happens

When I fill in the form and press Submit, the popup just shows "Unknown error occurred."
I tried many times. The vacuum itself works fine in the Tuya Smart / Smart Life app and
I can see the map there.

## My setup

- Home Assistant: 2026.11.1
- Tuya Vacuum Maps: v0.1.4 (installed from HACS)
- Vacuum: Tuvio TR04MLBB (Tuya, category `sd`)
- Device ID: `bf3b3caa50d885e8992jln`
- Server in the form: **Central Europe**
- Data Center of my Tuya project: **Central Europe**

I think Central Europe is the right one: my project is there and the other servers
answer with `28841107 data center is suspended` or `2007 cross-region`, so they are
definitely wrong.

## What I already tried

- Changed the server to every option in the list.
- Checked my Client ID and Client Secret again (the same keys work with another
  integration, so they are OK).
- Linked my app account again with the QR code.
- Restarted Home Assistant.
- Tried to add the integration while the vacuum was cleaning.
- Also tried `tuya_cloud_map_extractor` (the older project). It uses the same
  `realtime-map` request and fails too. I know it is discontinued, I just wanted to
  check if it works in a different way.

## What I found

I wrote a small Python script that calls the same API as the integration, to see the real
answer from Tuya (because HA only shows "Unknown error").

1. This request always returns an empty list:

   ```
   GET /v1.0/users/sweepers/file/bf3b3caa50d885e8992jln/realtime-map
   -> { "result": [], "success": true }
   ```

   I checked it 5 times during cleaning (the robot was moving, `clean_time` was 1–6 min),
   and it was always `[]`.

2. The HA log shows this (I think this is the real error):

   ```
   Error occurred while validating: 'NoneType' object has no attribute 'hex'
   ```

3. But the cloud does have map history for this device:

   ```
   GET /v1.0/users/sweepers/file/<id>/list?file_type=pic&page_no=1&page_size=5
   -> total_count: 54  (newest record 26.10.2026 12:28)

   GET /v1.0/users/sweepers/file/<id>/list?file_type=collect_recode&page_no=1&page_size=5
   -> total_count: 6
   ```

4. The device has these DPs (from the specifications): `path_data`, `command_trans`,
   `request` with values `get_map` / `get_path` / `get_both`. Maybe this vacuum sends the
   map over DP and not through the cloud map files? I'm not sure, I'm just guessing from
   the names.

5. I tried to ask the device for the map through the cloud API:

   ```
   POST /v1.0/devices/<id>/commands
   {"commands": [{"code": "request", "value": "get_map"}]}
   ```

   Tuya answered `true` and I can see the command in the device logs, but `path_data`
   stays empty for 90 seconds. Nothing came back.

6. In the device logs I also saw a base64 DP `command_trans` that contained a signed
   link like `.../common/1792568237-map_3.bin?X-Amz-...`. I downloaded that file, it is
   a gzip archive (about 397 KB after unpacking). The library could not parse it.

7. I also tried the mobile API that the Smart Life app itself uses (I logged in with my
   app account). `tuya.m.sweeper.cleaning.history.get` returns
   `{"datas": [], "totalCount": 0}` for this device — I tried with and without
   `startTime`/`endTime`, and `tuya.m.device.media.detail` returns an empty `dataList`
   for the map IDs from `/list`. So it looks like the map is sent to the app over
   MQTT (the `path_data` DP) and not through HTTP.

## My question

Is this vacuum just not supported, or am I doing something wrong?

I think the integration needs the realtime map file, and my vacuum never uploads it to
the cloud (maybe it only shows the map inside the app). If that's true, is there any
chance to use the history files from `/list` or the DP data instead?

I can share my script and the downloaded map files if it helps. I don't want to waste
your time, so if this model is simply not supported, just say so and I'll close the
issue.

Thanks!
