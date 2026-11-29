#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
export PYTHONPATH="$PWD/scripts:$PWD/portal"
stage=${1:?pilot, main ou qoe}
root=$(realpath -- "${2:?Diretório exclusivo de ensaio}")
[[ "$root" =~ ^/tmp/minicdn-047\.[A-Za-z0-9]+$ ]]
log="$root/${stage}-lifecycle.txt"
[[ ! -e "$log" ]]
runner=
worker=
inventory() {
    date -Ins
    docker ps --format '{{.Names}} {{.Status}}'
    docker network inspect minicdn-loadgen-044_lab minicdn-controller-ingress --format '{{.Name}} internal={{.Internal}} endpoints={{len .Containers}}'
    df -Pk "$root"
    free -m
}
cleanup() {
    status=$?
    trap - EXIT
    trap '' INT TERM HUP
    if [[ -n "$worker" ]]; then
        kill -TERM "$worker" 2>/dev/null || true
        wait "$worker" 2>/dev/null || true
    fi
    if [[ -n "$runner" ]]; then
        kill -TERM "$runner" 2>/dev/null || true
        wait "$runner" || status=1
    fi
    { echo FINAL; inventory; } >> "$log"
    exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
trap 'exit 129' HUP
{ echo INICIAL; inventory; } > "$log"
[[ "$(docker network inspect minicdn-loadgen-044_lab --format '{{.Internal}} {{len .Containers}} {{range .IPAM.Config}}{{.Subnet}}{{end}}')" == 'true 0 10.229.44.0/28' ]]
[[ "$(docker network inspect minicdn-controller-ingress --format '{{len .Containers}}')" == 0 ]]
test -s "$root/fixture/media-manifest.json"
if [[ ! -e "$root/lab/workspace.json" ]]; then
    python3 scripts/experiment.py init "$root/lab" --fixture "$root/fixture"
fi
project=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["project"])' "$root/lab/workspace.json")
[[ "$project" =~ ^minicdn-experiment-[a-f0-9]{10}$ ]]
if [[ "$stage" == pilot ]] && ! docker image inspect "$project-generator" "$project-portal" >/dev/null 2>&1; then
    timeout -k 10s 250s docker build --tag "$project-generator" generator >> "$log" 2>&1
    timeout -k 10s 250s docker build -f portal/Dockerfile --tag "$project-portal" . >> "$log" 2>&1
fi
python3 scripts/experiment.py serve "$root/lab" --no-build >> "$log" 2>&1 &
runner=$!
for ((n=0; n<150; n++)); do
    if grep -q '^Laboratório local ' "$log"; then break; fi
    kill -0 "$runner"
    sleep 1
done
grep -q '^Laboratório local ' "$log"
dest="$root/$stage"
if [[ "$stage" == qoe ]]; then
    python3 scripts/benchmarks/qoe.py "$root/lab" "$root/main/protocol.json" "$dest" &
else
    python3 scripts/benchmarks/campaign.py "$stage" "$root/lab" "$dest" &
fi
worker=$!
wait "$worker"
worker=
