import json
import time
import shutil
import subprocess
import sys
from pathlib import Path

root = Path.home()/".local/state/minicdn/platform-wan"
wan = root/"wan"
p = json.loads((root/"public/platform.json").read_text())

if (not p.get("online")
    or time.time()-p.get("heartbeat", 0) > 5
    or p.get("active")
    or p.get("wan_experiment")
    or (p.get("quick") or {}).get("clients")):
    sys.exit("Encerre a execução ativa primeiro.")

lease = wan/"lease.json"
meter = wan/"meter.json"

if meter.exists():
    if json.loads(meter.read_text()).get("pending"):
        sys.exit("Ainda existe uma transferência pendente.")

backup = wan/"history"/str(time.time_ns())
backup.mkdir(parents=True)

if meter.exists():
    shutil.copy2(meter, backup/meter.name)

if lease.exists():
    lease.rename(backup/lease.name)

subprocess.run([
    sys.executable, "scripts/experiment.py",
    "wan-open", str(root),
    "--attempts", "120",
    "--mib", "120",
    "--seconds", "1500"
], check=True)
