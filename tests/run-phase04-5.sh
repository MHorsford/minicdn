#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
run=$(realpath -m -- "${1:?Informe um diretório novo de evidências}")
mkdir -- "$run"
export CONTROLLER_PROJECT="minicdn-controller-$(python3 -c 'import secrets; print(secrets.token_hex(4))')"
export LOAD_FIXTURE
LOAD_FIXTURE=$(mktemp -d /tmp/minicdn-controller.XXXXXX)
root=$PWD
started=0
bounded() { timeout -k 4s "$@"; }
dc() { bounded 90s docker compose -p "$CONTROLLER_PROJECT" -f compose.loadgen.yml -f compose.controller.yml "$@"; }
inventory() {
    date '+%F %T %z'
    bounded 12s docker ps --format '{{.Names}} {{.Status}}'
    bounded 12s docker ps --filter status=paused --format '{{.Names}} {{.Status}}'
    bounded 12s docker network ls --format '{{.Name}}' | wc -l
    bounded 12s docker network inspect minicdn-loadgen-044_lab --format 'internal={{.Internal}} endpoints={{len .Containers}}'
    bounded 12s docker network inspect minicdn-controller-ingress --format 'ingresso endpoints={{len .Containers}}' 2>/dev/null || true
    for name in ffmpeg chrome chromium node; do pgrep -ax "$name" || true; done
}
cleanup() {
    local status=$?
    trap - EXIT
    trap '' HUP INT TERM
    set +e
    if (( started )); then
        dc stop -t 8 || status=1
        for name in $(docker ps --filter "label=com.docker.compose.project=$CONTROLLER_PROJECT" --format '{{.Names}}'); do
            bounded 20s docker stop -t 5 "$name" || true
            status=1
        done
        dc logs --no-color --no-log-prefix > "$run/compose-logs.txt" 2>&1
        dc ps -a --format '{{.Name}} {{.Status}}' >> "$run/inventory.txt"
        bounded 12s docker volume ls --filter "label=com.docker.compose.project=$CONTROLLER_PROJECT" \
            --format '{{.Name}}' >> "$run/inventory.txt"
    fi
    { echo FINAL; inventory; } >> "$run/inventory.txt"
    printf 'Fixture sintética preservada: %s\n' "$LOAD_FIXTURE" >> "$run/inventory.txt"
    exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
trap 'exit 129' HUP
{ echo INICIAL; inventory; } > "$run/inventory.txt"
{
    network=$(bash scripts/loadgen-network.sh)
    entrance=$(bash scripts/controller-network.sh)
    if [[ -n "${CONTROLLER_REUSE_FIXTURE:-}" ]]; then
        [[ "$CONTROLLER_REUSE_FIXTURE" =~ ^/tmp/minicdn-loadgen\.[a-zA-Z0-9]+$ ]]
        cp -a -- "$CONTROLLER_REUSE_FIXTURE/public" "$CONTROLLER_REUSE_FIXTURE/catalog.json" "$LOAD_FIXTURE/"
        printf 'ok\n' > "$LOAD_FIXTURE/catalog-state"
    else
        PYTHONPATH="$root/media-manager" bounded 120s python3 tests/portal_fixture.py generate "$LOAD_FIXTURE" \
            00000000000000000000000000000044
    fi
    chmod a+rX "$LOAD_FIXTURE"
    chmod -R a+rX "$LOAD_FIXTURE/public"
    if [[ -n "${CONTROLLER_BUILD_PROJECT:-}" ]]; then
        [[ "$CONTROLLER_BUILD_PROJECT" =~ ^minicdn-controller-[a-z0-9-]+$ ]]
        for name in portal generator; do
            bounded 12s docker image tag "$CONTROLLER_BUILD_PROJECT-$name" "$CONTROLLER_PROJECT-$name"
        done
    else
        bounded 300s docker compose -p "$CONTROLLER_PROJECT" -f compose.loadgen.yml -f compose.controller.yml build portal generator
    fi
    started=1
    dc up -d --no-build
    for service in portal catalog origin edge1 edge2 generator; do
        id=$(dc ps -q "$service")
        test "$(bounded 12s docker inspect --format '{{len .NetworkSettings.Networks}}' "$id")" = 1
        test -z "$(bounded 12s docker port "$id")"
    done
    ingress=$(dc ps -q ingress)
    test "$(bounded 12s docker network inspect --format '{{len .Containers}}' "$entrance")" = 1
    ports=$(bounded 12s docker port "$ingress")
    test "$(printf '%s\n' "$ports" | wc -l)" = 5
    for port in 8090 47080 47089 47181 47182; do
        printf '%s\n' "$ports" | grep -Fx "$port/tcp -> 127.0.0.1:$port"
    done
    test "$(bounded 12s docker network inspect --format '{{.Internal}} {{len .Containers}}' "$network")" = 'true 7'
    for edge in edge1 edge2; do
        test "$(dc exec -T "$edge" printenv EDGE_UPSTREAM)" = http://origin
        dc exec -T "$edge" nginx -T | grep -F 'set $edge_origin "http://origin";'
        dc exec -T "$edge" nginx -V 2>&1 | grep -o -- '--with-http_stub_status_module'
        dc exec -T "$edge" wget -q -O /dev/null http://origin/healthz
    done
    if dc exec -T generator python -c 'from urllib.request import urlopen; urlopen("http://edge1:8091/stub",timeout=2)' >"$run/private-status.txt" 2>&1; then
        echo 'stub_status aceitou um peer não autorizado'
        exit 1
    fi
    grep '403' "$run/private-status.txt"
    dc exec -T portal python - < tests/controller_unit.py
    if [[ "${CONTROLLER_FOCUS:-all}" == all || "${CONTROLLER_FOCUS:-all}" == protocol ]]; then
        bounded 200s python3 tests/controller_lab.py "$run"
        mkdir "$run/workload"
        dc cp generator:/results/controller-mixed/. "$run/workload"
    fi
    browser_status=0
    if [[ "${CONTROLLER_FOCUS:-all}" == all || "${CONTROLLER_FOCUS:-all}" == browser || "${CONTROLLER_FOCUS:-all}" == targeted ]]; then
        script=$(realpath tests/controller-browser.cjs)
        if [[ "${CONTROLLER_NODE:?Defina o caminho de Node para o teste de navegador}" == *.exe ]]; then
            export WSLENV="${WSLENV:+$WSLENV:}CONTROLLER_CHROME"
            # O Node do Windows lê a cópia no próprio filesystem.
            temp_windows=$(mktemp -d "${CONTROLLER_BROWSER_TMP:?Defina um diretório temporário no Windows}/minicdn-045.XXXXXX")
            cp "$script" "$temp_windows/controller-browser.cjs"
            bounded 85s "$CONTROLLER_NODE" "$(wslpath -w "$temp_windows/controller-browser.cjs")" > "$run/browser.json" || browser_status=$?
        else
            bounded 85s "$CONTROLLER_NODE" "$script" > "$run/browser.json" || browser_status=$?
        fi
    fi
    if [[ "${CONTROLLER_FOCUS:-all}" == all || "${CONTROLLER_FOCUS:-all}" == targeted ]]; then
        bounded 115s python3 tests/controller_failover.py "$run"
        mkdir "$run/failover-workload"
        dc cp generator:/results/controller-data-failover/. "$run/failover-workload"
    fi
    exit "$browser_status"
} > "$run/run.txt" 2>&1
