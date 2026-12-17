
#!/usr/bin/env bash
# Bridge reservada ao laboratório da 04.4, sem publicação de portas.
set -euo pipefail
timeout -k 3s 50s python3 - <<'PY'
import ipaddress
import json
import subprocess

NAME="minicdn-loadgen-044_lab"
SUBNET=ipaddress.ip_network("10.229.44.0/28")

def docker(*args):
    return subprocess.check_output(["docker",*args],text=True,timeout=15)

ids=docker("network","ls","-q").split()
networks=json.loads(docker("network","inspect",*ids))
for obj in networks:
    subnets=[ipaddress.ip_network(c["Subnet"]) for c in (obj["IPAM"]["Config"] or []) if c.get("Subnet")]
    if obj["Name"]==NAME:
        labels=obj["Labels"] or {}
        allowed=labels.get("org.minicdn.loadgen")=="local" or labels.get("com.docker.compose.project")=="minicdn-loadgen-044"
        if not (allowed and obj["Driver"]=="bridge" and obj["Internal"] and not obj["Containers"] and subnets==[SUBNET]):
            raise SystemExit("Rede de laboratório em uso ou divergente.")
    elif any(s.version==4 and s.overlaps(SUBNET) for s in subnets):
        raise SystemExit("A sub-rede do laboratório conflita com " + obj["Name"])
if not any(obj["Name"]==NAME for obj in networks):
    docker("network","create","--internal","--subnet",str(SUBNET),"--label","org.minicdn.loadgen=local",NAME)
print(NAME)
PY
