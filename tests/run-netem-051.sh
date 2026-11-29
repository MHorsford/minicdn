#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ $# -lt 2 || $# -gt 3 ]]; then
  echo 'Uso: tests/run-netem-051.sh WORKSPACE_PRIVADO FIXTURE_SINTETICA [CALIBRACAO_ANTERIOR]' >&2
  exit 2
fi
work=$1
fixture=$2
export DOCKER_HOST=unix:///var/run/docker.sock
unset DOCKER_CONTEXT
lab() { timeout -k 15s 220s python3 scripts/netem/lab.py "$work" "$@"; }
finish() {
  local rc=$?
  trap - EXIT
  local project=${work##*/}
  project=${project/./-}
  local admin
  admin=$(timeout 12s docker ps -q --filter "label=org.minicdn.netem.test=${project,,}") || rc=1
  if [[ -n $admin ]]; then timeout 20s docker stop -t 2 "$admin" >/dev/null || rc=1; fi
  lab stop >"$work/stop.txt" 2>&1 || { cat "$work/stop.txt"; rc=1; }
  {
    date -Iseconds
    docker ps --format '{{.Names}} {{.Status}}'
    docker network inspect minicdn-loadgen-044_lab minicdn-controller-ingress       --format '{{.Name}} {{.Internal}} endpoints={{len .Containers}}'
    ps -eo comm,args | awk '$1 ~ /^(python|python3|ffmpeg|iperf3|tcpdump)$/ && /scripts\/netem|netem_calibration.py/ {print}'
  } >"$work/inventory-final.txt"
  exit "$rc"
}
trap finish EXIT
trap 'exit 130' INT
trap 'exit 143' TERM HUP
lab start "$fixture" >"$work/start.txt" 2>&1 || { cat "$work/start.txt"; exit 1; }
args=()
if [[ $# -eq 3 ]]; then args=(--repeat-udp "$3"); fi
timeout -k 25s 15m python3 tests/netem_calibration.py "$work" "$fixture" "$work/calibration" "${args[@]}"
timeout -k 20s 5m python3 tests/netem_recovery.py "$work" "$work/recovery"
