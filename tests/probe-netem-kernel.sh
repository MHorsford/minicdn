#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
work=$(mktemp -d /tmp/minicdn-051-probe.XXXXXXXX)
printf 'Evidências locais: %s\n' "$work"
export DOCKER_HOST=unix:///var/run/docker.sock
unset DOCKER_CONTEXT
image=python:3.13.11-slim-trixie@sha256:2b9c9803c6a287cafa0a8c917211dddd23dcd2016f049690ee5219f5d3f1636e
name="minicdn-051-probe-${work##*.}"
export PYTHONPATH="$PWD/scripts/netem"
python3 -c 'from pathlib import Path; import sys; from lab import prepare_tools; prepare_tools(Path(sys.argv[1]))' "$work/tools"
trap 'timeout -k 2s 12s docker stop -t 2 "$name" >/dev/null 2>&1 || true' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM HUP
timeout -k 5s 32s docker run --name "$name" --network none --pull never --read-only --cap-drop ALL \
  --cap-add NET_ADMIN --cap-add NET_RAW --pids-limit 20 --cpus .5 --memory 64m \
  --security-opt no-new-privileges -e TC_LIB_DIR=/tools -v "$work/tools:/tools:ro" "$image" sh -euc '
tc() { /tools/ld-linux-x86-64.so.2 --library-path /tools /tools/tc "$@"; }
ip() { /tools/ld-linux-x86-64.so.2 --library-path /tools /tools/ip "$@"; }
ping() { /tools/ld-linux-x86-64.so.2 --library-path /tools /tools/ping "$@"; }
uname -r
readlink /proc/self/ns/net
grep ^Cap /proc/self/status
ip -br addr
ip route show table all
tc -V
tc -s qdisc show dev lo
ping -c 5 -i .15 -W 1 127.0.0.1
tc qdisc add dev lo root handle 51: netem delay 25ms limit 100
ping -c 5 -i .15 -W 1 127.0.0.1
tc -s qdisc show dev lo
tc qdisc del dev lo root handle 51:
tc qdisc add dev lo root handle 52: tbf rate 5mbit burst 16kb latency 200ms
tc -s qdisc show dev lo
tc qdisc del dev lo root handle 52:
ip link add p51a type veth peer name p51b
ip -d link show p51a
ip link del p51a
tc -s qdisc show dev lo
' | tee "$work/kernel.txt"
