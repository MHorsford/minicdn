#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
fixture=$(realpath -- "${1:?Fixture sintética}")
out=$(realpath -m -- "${2:?Diretório novo}")
net=${3:?Rede Docker de ensaio encerrado}
[[ "$fixture" =~ ^/tmp/minicdn-[A-Za-z0-9.-]+$ ]]
test -s "$fixture/catalog.json"
[[ "$net" =~ ^minicdn-(abr-[a-f0-9]{8}-(before|main)_default|portal-test-[a-f0-9]{8}-net)$ ]]
[[ "$(docker network inspect "$net" --format '{{len .Containers}}')" == 0 ]]
mkdir -- "$out"
base="minicdn-playback-modes-$(python3 -c 'import secrets;print(secrets.token_hex(4))')"
temp=$(mktemp -d "${EXPERIMENT_BROWSER_TMP:-/tmp}/minicdn-mode.XXXXXXXX")
printf 'networks:\n  default:\n    name: %s\n    external: true\n' "$net" > "$out/network.yml"
export PORTAL_TEST_FIXTURE="$fixture" PORTAL_TEST_NETWORK="$net"
export PORTAL_PORT=8090 PORTAL_CATALOG_ORIGIN=http://127.0.0.1:47089 PORTAL_DIRECT_ORIGIN=http://127.0.0.1:47080
export PORTAL_EDGE_01=http://127.0.0.1:47181 PORTAL_EDGE_02=http://127.0.0.1:47182
export EDGE1_PORT=47181 EDGE2_PORT=47182 EDGE_UPSTREAM=http://origin EDGE_BROWSER_CACHE=inherit
export EDGE_PLAYER_ORIGIN=http://127.0.0.1:8090 EDGE_CACHE_MODE=enabled EDGE_CACHE_LOCK=on EDGE_CACHE_STALE=strict
dc() {
    local stack=$1; shift
    case "$stack" in
        origin) timeout -k 5s 85s docker compose --env-file /dev/null -p "$base-origin" -f tests/compose.portal-test.yml "$@" ;;
        portal) timeout -k 5s 110s docker compose --env-file /dev/null -p "$base-portal" -f compose.portal.yml "$@" ;;
        edges) timeout -k 5s 85s docker compose --env-file /dev/null -p "$base-edges" -f compose.edges.yml -f "$out/network.yml" "$@" ;;
    esac
}
inventory() {
    date -Ins
    docker ps --format '{{.Names}} {{.Status}}'
    docker network inspect "$net" --format '{{.Name}} {{len .Containers}}'
}
cleanup() {
    local code=$?
    trap - EXIT
    trap '' INT TERM HUP
    set +e
    for stack in portal edges origin; do dc "$stack" stop -t 4 >> "$out/compose.txt" 2>&1 || code=1; done
    dc edges logs --no-color --no-log-prefix > "$out/edges.txt" 2>&1
    { echo FINAL; inventory; docker ps -a --filter "name=$base" --format '{{.Names}} {{.Status}}'; } >> "$out/inventory.txt"
    exit "$code"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
trap 'exit 129' HUP
{ echo INITIAL; inventory; } > "$out/inventory.txt"
{
    dc portal build
    dc origin up -d --pull never
    dc edges up -d --pull never --wait --wait-timeout 40
    dc portal up -d --no-build --wait --wait-timeout 45
    for edge in edge1 edge2; do dc edges exec -T "$edge" nginx -t; done
} > "$out/compose.txt" 2>&1
for edge in 47181 47182; do
    url="http://127.0.0.1:$edge"
    test "$(curl -sS --max-time 4 -o /dev/null -w '%{http_code}' "$url/_diag/browser-cache")" = 403
    test "$(curl -fsS --max-time 4 -H 'Origin: http://127.0.0.1:8090' "$url/_diag/browser-cache")" = experimental-v1
done
cp tests/{experiment-browser,playback-modes}.cjs "$temp/"
script="$temp/playback-modes.cjs"
if [[ "${EXPERIMENT_NODE:?}" == *.exe ]]; then
    export WSLENV="${WSLENV:+$WSLENV:}EXPERIMENT_CHROME"
    script=$(wslpath -w "$script")
fi
timeout -k 12s 165s "$EXPERIMENT_NODE" "$script" > "$out/browser.jsonl" 2> "$out/browser.txt"
