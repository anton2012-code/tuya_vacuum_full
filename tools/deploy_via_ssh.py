"""Upload integration files to HAOS via SSH password login, restart addon."""
import json
import os
import paramiko
import stat
import time

HOST = "91.122.55.21"
PORT = 22
USER = "hassio"
PASS = os.environ["HA_PASSWORD"]
DEST = "/config/custom_components/tuya_vacuum_full"

# everything under custom_components/tuya_vacuum_full/
src = "custom_components/tuya_vacuum_full"

c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(HOST, port=PORT, username=USER, password=PASS, timeout=30,
          look_for_keys=False, allow_agent=False)

sftp = c.open_sftp()
remote_root = "/config/custom_components"
sftp.mkdir(remote_root, mode=0o755)  # may exist
sftp.mkdir(f"{remote_root}/tuvio_vacuum_full", mode=0o755)

count = 0
for root, dirs, files in os.walk("custom_components/tuya_vacuum_full"):
    for f in files:
        local = os.path.join(root, f)
        rel = os.path.relpath(local, "custom_components/tuya_vacuum_full")
        dst = f"/config/custom_components/tuya_vacuum_full/{rel}"
        sftp.put(local, dst)
        count += 1
print(f"uploaded {count} files")

sftp.close()
c.exec_command("systemctl restart home-assistant", timeout=10)
print("restarted HA; waiting ~40 s for setup...")
import time as _t
for i in range(8):
    _t.sleep(5)
    c.exec_command("systemctl is-active home-assistant")
c.close()
print("done")
