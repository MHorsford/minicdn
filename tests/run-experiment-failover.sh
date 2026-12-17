#!/usr/bin/env bash
# Ensaio D05 complementar, limitado à aba temporária e ao Edge do workspace sintético.
set -euo pipefail
cd "$(dirname "$0")/.."
lab=$(realpath -- "${1:?Workspace sintético existente}")
out=$(realpath -m -- "${2:?Diretório novo de evidências}")
[[ "$lab" =~ ^/tmp/minicdn-experiment\.[a-zA-Z0-9]+/lab$ ]]
mkdir -- "$out"
mapfile -t config < <(python3 - "$lab/workspace.json" <<'PY'
import json,sys
data=json.load(open(sys.argv[1]))
print(data["project"])
print(data["fixture"])
PY
)
[[ "${#config[@]}" == 2 ]] || { echo "Workspace sintético inexistente ou inválido."; exit 1; }
project=${config[0]}
[[ "$project" =~ ^minicdn-experiment-[a-f0-9]{10}$ ]]
export EXPERIMENT_ROOT="$lab" LOAD_FIXTURE="${config[1]}"
temp=$(mktemp -d "${EXPERIMENT_BROWSER_TMP:-/tmp}/minicdn-046-failover.XXXXXX")
runner=
nodejob=
cache_status=0
readiness_status=0
dc() { timeout -k 5s 34s docker --host unix:///var/run/docker.sock compose --env-file /dev/null -p "$project" -f compose.loadgen.yml -f compose.controller.yml -f compose.experiment.yml "$@"; }
inventory() {
  date '+%F %T %z'
  docker ps --format '{{.Names}} {{.Status}}'
  for net in minicdn-loadgen-044_lab minicdn-controller-ingress; do
    docker network inspect "$net" --format '{{.Name}} {{len .Containers}}'
  done
}
cleanup() {
  result=$?
  trap - EXIT
  trap '' INT TERM HUP
  set +e
  if [[ -n "$nodejob" ]]; then
    kill -TERM "$nodejob" 2>/dev/null || true
    wait "$nodejob" || true
  fi
  if [[ -n "$runner" ]]; then
    kill -TERM "$runner" 2>/dev/null || true
    wait "$runner" || result=1
  fi
  { echo FINAL; inventory; } >> "$out/inventory.txt"
  exit "$result"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
trap 'exit 129' HUP
{ echo INICIAL; inventory; } > "$out/inventory.txt"
test -z "$(dc ps -q)"
build=()
if [[ "${EXPERIMENT_REBUILD:-0}" != 1 ]]; then build=(--no-build); fi
python3 scripts/experiment.py serve "$lab" "${build[@]}" > "$out/runner.txt" 2>&1 &
runner=$!
for ((n=0; n<280; n++)); do
  if grep -q '^Laboratório local' "$out/runner.txt"; then break; fi
  kill -0 "$runner"
  sleep 1
done
grep -q '^Laboratório local' "$out/runner.txt"
cp tests/experiment-{browser,browser-cache,failover}.cjs "$temp/"
entry="$temp/experiment-failover.cjs"
cache_entry="$temp/experiment-browser-cache.cjs"
shared="$temp"
if [[ "${EXPERIMENT_NODE:?Defina Node}" == *.exe ]]; then
  export WSLENV="${WSLENV:+$WSLENV:}EXPERIMENT_CHROME"
  entry=$(wslpath -w "$entry")
  cache_entry=$(wslpath -w "$cache_entry")
  shared=$(wslpath -w "$shared")
fi
if [[ "${EXPERIMENT_VERIFY_CACHE:-0}" == 1 ]]; then
  timeout -k 8s 72s "$EXPERIMENT_NODE" "$cache_entry" > "$out/cache-browser.json" 2> "$out/cache-browser.txt" || cache_status=$?
  printf '%s\n' "$cache_status" > "$out/cache-exit.txt"
  if [[ "${EXPERIMENT_CACHE_ONLY:-0}" == 1 ]]; then exit "$cache_status"; fi
fi
if [[ "${EXPERIMENT_VERIFY_RUNNER:-${EXPERIMENT_VERIFY_CACHE:-0}}" == 1 ]]; then
  timeout -k 5s 125s python3 tests/experiment-benchmark-readiness.py "$lab" "$out/runner-readiness.json" \
    > "$out/runner-readiness.txt" 2>&1 || readiness_status=$?
  printf '%s\n' "$readiness_status" > "$out/runner-readiness-exit.txt"
fi
timeout -k 8s 132s "$EXPERIMENT_NODE" "$entry" "$shared" > "$out/failover-browser.json" 2> "$out/browser.txt" &
nodejob=$!
for ((n=0; n<57; n++)); do
  if [[ -s "$temp/trigger.json" ]]; then break; fi
  kill -0 "$nodejob"
  sleep 1
done
test -s "$temp/trigger.json"
cp "$temp/trigger.json" "$out/before-stop.json"
dc stop -t 2 edge1 >> "$out/runner.txt" 2>&1
date -Ins > "$out/edge-stop.txt"
touch "$temp/edge-stopped"
wait "$nodejob"
nodejob=
exit $(( cache_status != 0 || readiness_status != 0 ))
