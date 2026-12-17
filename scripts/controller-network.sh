#!/usr/bin/env bash
# A bridge de ingresso publica apenas as portas TCP fixas do relay no loopback.
set -euo pipefail
timeout -k 3s 50s python3 - <<'PY'
import ipaddress
import json
import subprocess

name = "minicdn-controller-ingress"
subnet = ipaddress.ip_network("10.229.45.0/29")
found = False


def docker(*args):
    return subprocess.check_output(["docker", *args], timeout=15, text=True)


for obj in json.loads(docker("network", "inspect", *docker("network", "ls", "-q").split())):
    ranges = [ipaddress.ip_network(config["Subnet"])
              for config in obj["IPAM"]["Config"] or [] if config.get("Subnet")]
    if obj["Name"] == name:
        if (obj["Driver"] != "bridge" or obj["Internal"] or obj["Containers"]
                or (obj["Labels"] or {}).get("org.minicdn.controller") != "loopback"
                or ranges != [subnet] or obj["IPAM"]["Config"][0]["Gateway"] != "10.229.45.1"):
            raise SystemExit("Bridge de ingresso em uso ou divergente.")
        found = True
    elif any(other.version == 4 and other.overlaps(subnet) for other in ranges):
        raise SystemExit("Sub-rede de ingresso em conflito com " + obj["Name"])
if not found:
    docker("network", "create", "--subnet", str(subnet), "--gateway", "10.229.45.1",
           "--label", "org.minicdn.controller=loopback", name)
print(name)
PY
