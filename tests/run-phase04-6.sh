#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
root=$PWD
out=$(realpath -m -- "${1:?Informe diretório novo para evidências}")
mkdir -- "$out"
work=$(mktemp -d /tmp/minicdn-experiment.XXXXXX)
lab="${EXPERIMENT_TEST_WORKSPACE:-$work/lab}"
stage="${EXPERIMENT_STAGE:-pilots}"
[[ "$stage" =~ ^(pilots|actions|browser|recovery|verification)$ ]]
if [[ -n "${EXPERIMENT_TEST_WORKSPACE:-}" ]]; then
  [[ "$lab" =~ ^/tmp/minicdn-experiment\.[a-zA-Z0-9]+/lab$ ]]
fi
fixture=${EXPERIMENT_TEST_FIXTURE:-"$work/fixture"}
pid=
build=()
inventory() {
  date '+%F %T %z'
  docker ps --format '{{.Names}} {{.Status}}'
  docker ps --filter status=paused --format '{{.Names}} {{.Status}}'
  docker network ls -q | wc -l
  for net in minicdn-loadgen-044_lab minicdn-controller-ingress; do
    docker network inspect "$net" --format '{{.Name}} {{.Internal}} {{len .Containers}}' || true
  done
  for proc in ffmpeg chrome chromium node; do pgrep -ax "$proc" || true; done
}
cleanup() {
  code=$?
  trap - EXIT
  trap '' INT TERM HUP
  set +e
  if [[ -n "$pid" ]]; then
    kill -TERM "$pid" 2>/dev/null || true
    wait "$pid"
  fi
  { echo FINAL; inventory; echo "Workspace e caches: $work"; } >> "$out/inventory.txt"
  if [[ -d "$lab/public/runs" ]]; then
    cp -a "$lab/public/runs" "$out/"
  fi
  exit "$code"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
trap 'exit 129' HUP
{ echo INICIAL; inventory; } > "$out/inventory.txt"
if [[ -z "${EXPERIMENT_TEST_WORKSPACE:-}" && -z "${EXPERIMENT_TEST_FIXTURE:-}" ]]; then
  mkdir "$fixture"
  PYTHONPATH="$root/media-manager" timeout -k 5s 120s python3 tests/portal_fixture.py generate "$fixture" 00000000000000000000000000000044
  chmod a+rX "$fixture"
  chmod -R a+rX "$fixture/public"
fi
if [[ -z "${EXPERIMENT_TEST_WORKSPACE:-}" ]]; then
  python3 scripts/experiment.py init "$lab" --fixture "$fixture"
elif [[ "${EXPERIMENT_REBUILD:-0}" != 1 ]]; then
  build=(--no-build)
fi
start_runner() {
  python3 scripts/experiment.py serve "$lab" "${build[@]}" "$@" >> "$out/runner.txt" 2>&1 &
  pid=$!
  for ((n=0; n<360; n++)); do
    if [[ -f "$lab/public/platform.json" ]] && python3 -c 'import json,sys,time; d=json.load(open(sys.argv[1])); sys.exit(not(d["online"] and time.time()-d["heartbeat"]<3))' "$lab/public/platform.json" && grep -q 'Laboratório local' "$out/runner.txt"; then
      return
    fi
    kill -0 "$pid"
    sleep 1
  done
  return 1
}
start_runner
browser() {
    source=$(realpath tests/experiment-browser.cjs)
    data=$(realpath scenarios/experiments/exploratory.json)
    if [[ "${EXPERIMENT_NODE:?Defina caminho de node}" == *.exe ]]; then
      dest=$(mktemp -d "${EXPERIMENT_BROWSER_TMP:?Defina diretório temporário Windows}/minicdn-046.XXXXXX")
      cp "$source" "$data" "$dest/"
      source=$(wslpath -w "$dest/experiment-browser.cjs")
      data=$(wslpath -w "$dest/exploratory.json")
      export WSLENV="${WSLENV:+$WSLENV:}EXPERIMENT_CHROME"
    fi
    timeout -k 8s 155s "$EXPERIMENT_NODE" "$source" "$data" > "$out/browser.json" 2> "$out/browser.txt"
}
case "$stage" in
  pilots)
    timeout -k 8s 7m python3 tests/experiment_pilot.py "$lab" "$out" > "$out/pilot.txt" 2>&1
    ;;
  actions)
    timeout -k 8s 5m python3 tests/experiment_actions.py "$lab" "$out" > "$out/actions.txt" 2>&1
    ;;
  browser) browser ;;
  verification)
    timeout -k 8s 5m python3 tests/experiment_actions.py "$lab" "$out" > "$out/actions.txt" 2>&1
    browser
    ;;
  recovery)
    timeout -k 8s 2m python3 tests/experiment_recovery.py "$lab" "$out" component > "$out/recovery.txt" 2>&1
    timeout -k 8s 2m python3 tests/experiment_recovery.py "$lab" "$out" trigger >> "$out/recovery.txt" 2>&1
    kill -KILL "$pid"
    wait "$pid" || true
    pid=
    # A linha de prontidão anterior não é aceita no restart.
    cp "$out/runner.txt" "$out/runner-before.txt"
    : > "$out/runner.txt"
    start_runner --recover
    timeout -k 8s 2m python3 tests/experiment_recovery.py "$lab" "$out" verify >> "$out/recovery.txt" 2>&1
    ;;
esac
