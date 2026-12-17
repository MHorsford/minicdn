
#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
run=$(realpath -m -- "${1:?Informe um diretório novo de evidências}")
mkdir -- "$run"
root=$PWD
export LOAD_FIXTURE
LOAD_FIXTURE=$(mktemp -d /tmp/minicdn-loadgen.XXXXXX)
project="${LOAD_PROJECT:-minicdn-loadgen-044-$(python3 -c 'import secrets; print(secrets.token_hex(4))')}"
[[ "$project" =~ ^minicdn-loadgen-[a-z0-9-]+$ ]]
fixture=$LOAD_FIXTURE
export PYTHONDONTWRITEBYTECODE=1
started=0
bounded() { timeout -k 4s "$@"; }
dc() { bounded 85s docker compose -p "$project" -f compose.loadgen.yml "$@"; }
inventory() {
    date '+%F %T %z'
    bounded 10s docker ps --format '{{.Names}} {{.Status}}'
    bounded 10s docker network ls --filter "name=^minicdn-loadgen-044_lab$" --format '{{.Name}}'
    pgrep -ax ffmpeg || true
}
cleanup() {
    local result=$?
    trap - EXIT
    trap '' HUP INT TERM
    set +e
    if [[ "$started" == 1 ]]; then
        dc stop -t 7 >/dev/null 2>&1 || result=1
        jobs=$(bounded 12s docker ps --filter "label=com.docker.compose.project=$project" -q)
        if [[ -n "$jobs" ]]; then
            while read -r id; do bounded 15s docker stop -t 4 "$id" >/dev/null; done <<< "$jobs"
            result=1
        fi
        dc logs --no-log-prefix --no-color edge1 edge2 origin > "$run/access.txt" 2>&1
        dc ps -a --format '{{.Name}} {{.Status}}' >> "$run/resources.txt"
        bounded 10s docker volume ls --filter "label=com.docker.compose.project=$project" --format '{{.Name}}' >> "$run/resources.txt"
    fi
    { echo FINAL; inventory; printf 'Fixture sintética preservada: %s\n' "$fixture"; } >> "$run/resources.txt"
    tail -12 "$run/run.txt" >&3 2>/dev/null
    exit "$result"
}
exec 3>&1
trap cleanup EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM
{ echo INICIAL; inventory; } > "$run/resources.txt"
{
    test -z "$(bounded 12s docker ps -a -q --filter "label=com.docker.compose.project=$project")"
    test -z "$(bounded 12s docker volume ls -q --filter "label=com.docker.compose.project=$project")"
    network=$(bash scripts/loadgen-network.sh)
    echo "Rede interna de laboratório verificada: $network"
    if [[ -n "${LOAD_REUSE_FIXTURE:-}" ]]; then
        [[ "$LOAD_REUSE_FIXTURE" =~ ^/tmp/minicdn-loadgen\.[a-zA-Z0-9]+$ ]]
        cp -a -- "$LOAD_REUSE_FIXTURE/public" "$LOAD_REUSE_FIXTURE/catalog.json" "$fixture/"
        printf 'ok\n' > "$fixture/catalog-state"
    else
        PYTHONPATH="$root/media-manager" bounded 120s python3 tests/portal_fixture.py generate "$fixture" 00000000000000000000000000000044
    fi
    chmod a+rX "$fixture"
    chmod -R a+rX "$fixture/public"
    # Fixa uma imagem já construída na revisão em teste se informada.
    if [[ -n "${LOADGEN_IMAGE:-}" ]]; then
        bounded 20s docker image tag "$LOADGEN_IMAGE" "$project-generator"
    else
        bounded 240s docker compose -p "$project" -f compose.loadgen.yml build generator
    fi
    started=1
    dc up -d --no-build
    for service in generator origin catalog edge1 edge2; do
        id=$(dc ps -q "$service")
        test "$(bounded 12s docker inspect --format '{{len .NetworkSettings.Networks}}' "$id")" = 1
        test -z "$(bounded 12s docker port "$id")"
    done
    test "$(bounded 12s docker network inspect --format '{{.Internal}} {{len .Containers}}' "$network")" = 'true 5'
    dc exec -T generator python - <<'PYTHON_READY'
from time import monotonic, sleep
from urllib.error import URLError
from urllib.request import urlopen

deadline = monotonic() + 30
while True:
    try:
        with urlopen("http://127.0.0.1:8110/healthz", timeout=1) as response:
            if response.status == 200:
                break
    except (URLError, TimeoutError):
        if monotonic() >= deadline:
            raise
        sleep(.25)
PYTHON_READY
    for edge in edge1 edge2; do
        test "$(dc exec -T "$edge" printenv EDGE_UPSTREAM)" = http://origin
        dc exec -T "$edge" nginx -T | grep -F 'set $edge_origin "http://origin";'
        dc exec -T "$edge" wget -q -O /dev/null http://origin/healthz
    done
    echo "Trava local: rede interna exclusiva, sem portas, upstream efetivo http://origin nos Edges."
    if [[ "${LOAD_FOCUS:-}" == final ]]; then
        dc exec -T generator python - < tests/loadgen_final.py
        dc exec -T generator python - < tests/loadgen_faults.py
        mkdir "$run/runs"
        dc cp generator:/results/. "$run/runs"
        exit 0
    fi
    for arg in 'one load-one' 'five load-five' 'ten load-ten'; do
        read -r file id <<< "$arg"
        dc exec -T generator python -m loadgen run "scenarios/$file.json" --run-id "$id"
    done
    dc exec -T generator python -m loadgen run scenarios/ten-replay.json --run-id load-replay \
       --trace-in /results/load-ten/trace.json
    dc exec -T generator python - < tests/loadgen_control.py
    dc exec -T generator python - < tests/loadgen_faults.py
    dc exec -T generator python -m loadgen summarize /results/load-ten
    bounded 15s docker stats --no-stream --format '{{.Name}} {{.CPUPerc}} {{.MemUsage}} {{.PIDs}}' "$(dc ps -q generator)"
    mkdir "$run/runs"
    dc cp generator:/results/. "$run/runs"
    python3 tests/loadgen_results.py "$run/runs" "$fixture"
} > "$run/run.txt" 2>&1
