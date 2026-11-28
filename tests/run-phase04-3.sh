
#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
root=$PWD
run=$(realpath -m -- "$1")
mkdir -- "$run"
project="minicdn-portal-test-$(python3 -c 'import secrets; print(secrets.token_hex(4))')"
work=$(mktemp -d /tmp/minicdn-portal.XXXXXX)
export PORTAL_TEST_FIXTURE=$work
browser_work=
bounded() { timeout -k 4s "$@"; }
portal() { bounded 110s docker compose -p "$project-portal" -f compose.portal.yml "$@" </dev/null; }
source_lab() { bounded 65s docker compose -p "$project-origin" -f tests/compose.portal-test.yml "$@" </dev/null; }
edges() { bounded 65s docker compose -p "$project-edges" -f compose.edges.yml -f "$work/network.yml" "$@" </dev/null; }
inventory() {
    bounded 12s docker ps --format '{{.Names}} {{.Status}}'
    if [[ -n "${PORTAL_TEST_NETWORK:-}" ]]; then
        bounded 12s docker network inspect --format '{{len .Containers}} endpoints ativos' "$PORTAL_TEST_NETWORK"
    fi
}
cleanup() {
    local status=$?
    trap - EXIT
    trap '' HUP INT TERM
    set +e
    if [[ -f "$work/network.yml" ]]; then
        portal stop -t 5 || status=1
        edges stop -t 5 || status=1
        source_lab stop -t 5 || status=1
        edges logs --no-color --no-log-prefix > "$run/edge-logs.txt" 2>&1
        source_lab logs --no-color > "$run/origin-logs.txt" 2>&1
        portal logs --no-color > "$run/portal-logs.txt" 2>&1
    fi
    { echo 'FINAL'; inventory; } >> "$run/resources.txt"
    while IFS= read -r name; do
        if [[ "$name" == "$project-"* ]]; then
            bounded 15s docker stop -t 5 "$name" >/dev/null || true
            status=1
        fi
    done < <(bounded 12s docker ps --format '{{.Names}}')
    if [[ -n "$browser_work" ]]; then
        rm -f -- "$browser_work/portal-browser.cjs"
        rmdir -- "$browser_work"
    fi
    printf 'Contêineres preservados, isolados pelo prefixo %s\n' "$project" >> "$run/resources.txt"
    bounded 12s docker ps -a --filter "name=$project" --format '{{.Names}} {{.Status}}' >> "$run/resources.txt"
    bounded 12s docker volume ls --filter "name=$project" --format '{{.Name}}' >> "$run/resources.txt"
    echo "Fixture HLS preservada em $work para auditoria local." >> "$run/resources.txt"
    exit "$status"
}
trap cleanup EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM
{
    echo "INICIAL"
    inventory
    ps -eo comm | awk '$0 ~ /^(chromium|chrome|ffmpeg)$/'
} > "$run/resources.txt"
if [[ -z "${PORTAL_TEST_NETWORK:-}" ]]; then
    PORTAL_TEST_NETWORK="$project-net"
    bounded 15s docker network create --label "com.docker.compose.project=$project" "$PORTAL_TEST_NETWORK"
fi
export PORTAL_TEST_NETWORK
label=$(bounded 12s docker network inspect --format '{{index .Labels "com.docker.compose.project"}}' "$PORTAL_TEST_NETWORK")
endpoints=$(bounded 12s docker network inspect --format '{{len .Containers}}' "$PORTAL_TEST_NETWORK")
[[ "$label" =~ ^minicdn-abr-[0-9a-f]{8}-(before|main)$ || "$label" =~ ^minicdn-portal-test-[0-9a-f]{8}$ ]]
[[ "$endpoints" == 0 ]]
cat > "$work/network.yml" <<YAML
networks:
  default:
    name: $PORTAL_TEST_NETWORK
    external: true
YAML
export PORTAL_PORT=8090 PORTAL_CATALOG_ORIGIN=http://127.0.0.1:47089 PORTAL_DIRECT_ORIGIN=http://127.0.0.1:47080
export PORTAL_EDGE_01=http://127.0.0.1:47181 PORTAL_EDGE_02=http://127.0.0.1:47182
export EDGE1_PORT=47181 EDGE2_PORT=47182 EDGE_UPSTREAM=http://origin EDGE_BROWSER_CACHE=no-store
export EDGE_PLAYER_ORIGIN=http://127.0.0.1:8090 EDGE_CACHE_MODE=enabled EDGE_CACHE_LOCK=on EDGE_CACHE_STALE=strict
export PYTHONDONTWRITEBYTECODE=1
{
    if [[ -n "${PORTAL_TEST_IMAGE:-}" ]]; then
        bounded 25s docker image tag "$PORTAL_TEST_IMAGE" "$project-portal-portal"
    else
        portal build portal
    fi
    if [[ -n "${PORTAL_TEST_REUSE:-}" ]]; then
        [[ "$PORTAL_TEST_REUSE" =~ ^/tmp/minicdn-portal\.[a-zA-Z0-9]+$ ]]
        cp -a -- "$PORTAL_TEST_REUSE/public" "$PORTAL_TEST_REUSE/catalog.json" "$work/"
        printf 'ok\n' > "$work/catalog-state"
    else
        PYTHONPATH="$root/media-manager" bounded 120s python3 tests/portal_fixture.py generate "$work"
    fi
    chmod a+rX "$work"
    chmod -R a+rX "$work/public"
    source_lab up -d
    edges up -d --wait --wait-timeout 36
    portal up -d --no-build --wait --wait-timeout 36
    browser_work=$(mktemp -d "${PORTAL_TEST_BROWSER_TMP:-/tmp}/minicdn-043-browser.XXXXXX")
    cp tests/portal-browser.cjs "$browser_work/"
    script="$browser_work/portal-browser.cjs"
    data="$work"
    out="$run"
    if [[ "$PORTAL_TEST_NODE" == *.exe ]]; then
        export WSLENV="${WSLENV:+$WSLENV:}PORTAL_TEST_CHROME:PORTAL_TEST_PLAYWRIGHT:PORTAL_TEST_FOCUS"
        script=$(wslpath -w "$script")
        data=$(wslpath -w "$data")
        out=$(wslpath -w "$out")
    fi
    bounded 140s "$PORTAL_TEST_NODE" "$script" "$data" "$out" </dev/null
} > "$run/run.txt" 2>&1
