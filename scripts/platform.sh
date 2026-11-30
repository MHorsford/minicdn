#!/usr/bin/env bash
set -euo pipefail
repo=$(cd "$(dirname "$0")/.." && pwd)
cd "$repo"
work=${MINICDN_WORKSPACE:-"$HOME/.local/state/minicdn/platform-wan"}
port=${MINICDN_PORTAL_PORT:-8090}
op=${1:-}
mkdir -p "$(dirname "$work")"
work=$(realpath -m "$work")
exec 9>"$work.operator.lock"
flock -n 9 || { echo "Já há outra operação para este workspace." >&2; exit 1; }
pidfile="$work/runner.pid"

running() {
    [[ -f "$pidfile" ]] || return 1
    read -r pid < "$pidfile"
    [[ "$pid" =~ ^[0-9]+$ && -r "/proc/$pid/cmdline" ]] || return 1
    local -a args
    mapfile -d '' -t args < "/proc/$pid/cmdline"
    [[ ${args[1]:-} == "$repo/scripts/experiment.py" && ${args[2]:-} == serve && ${args[3]:-} == "$work" ]]
}

case "$op" in
    start)
        if running; then
            printf 'Portal local em http://127.0.0.1:%s\n' "$port"
            exit 0
        fi
        origin=${MINICDN_WAN_ORIGIN:-$(python3 -c 'import sys
from pathlib import Path
file = Path(".env.edges")
if file.is_file():
    for line in file.read_text().splitlines():
        if line.startswith("EDGE_UPSTREAM="):
            print(line.partition("=")[2].strip().strip(chr(34)).strip(chr(39)))
            break')}
        if [[ ! -f "$work/workspace.json" ]]; then
            [[ -n "$origin" ]] || { echo "Configure EDGE_UPSTREAM em .env.edges." >&2; exit 1; }
            python3 scripts/experiment.py init "$work" --wan-origin "$origin" --portal-port "$port"
        fi
        python3 - "$work/workspace.json" "$port" "$origin" <<'PY'
import json,sys
state=json.load(open(sys.argv[1]))
if not state.get("wan_origin") or state.get("portal_port") != int(sys.argv[2]):
    raise SystemExit("O workspace selecionado pertence a outro perfil ou porta.")
if sys.argv[3] and sys.argv[3] != state["wan_origin"]:
    raise SystemExit("Use outro workspace para alterar o Origin autorizado.")
PY
        legacy=()
        if [[ "$port" = 8090 ]]; then
            # Migração dos dois projetos usados pelo start.sh anterior, somente deste checkout.
            while read -r id; do
                owner=$(docker inspect --format '{{index .Config.Labels "com.docker.compose.project.working_dir"}}' "$id")
                [[ "$owner" = "$repo" ]] && legacy+=("$id")
            done < <(for p in minicdn-portal minicdn-edges; do docker ps -q --filter "label=com.docker.compose.project=$p"; done)
            if (("${#legacy[@]}")); then
                timeout 40s docker stop "${legacy[@]}" >/dev/null
            fi
        fi
        log="$work/runner.log"
        touch -- "$log"
        first_line=$(( $(wc -l < "$log") + 1 ))
        nohup python3 "$repo/scripts/experiment.py" serve "$work" --netem --recover \
            9>&- </dev/null >>"$log" 2>&1 &
        pid=$!
        printf '%s\n' "$pid" > "$pidfile"
        for ((check=0; check<410; check++)); do
            if ! kill -0 "$pid" 2>/dev/null; then break; fi
            if python3 - "$work/public/platform.json" <<'PY'
import json,sys,time
try:
    status=json.load(open(sys.argv[1]))
    assert status["online"] and status["inventory"]["edge_path"] == "https-direct" and time.time()-status["heartbeat"] < 3
except (OSError,ValueError,KeyError,TypeError,AssertionError):
    raise SystemExit(1)
PY
            then
                printf 'Portal local em http://127.0.0.1:%s\n' "$port"
                exit 0
            fi
            sleep 1
        done
        if running; then kill -TERM "$pid"; fi
        if (("${#legacy[@]}")); then timeout 55s docker start "${legacy[@]}" >/dev/null || true; fi
        tail -n "+$first_line" "$log" | tail -n 12 >&2
        exit 1
        ;;
    stop)
        if ! running; then
            if [[ -f "$work/workspace.json" ]]; then
                project=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["project"])' "$work/workspace.json")
                if [[ -n $(docker ps -q --filter "label=com.docker.compose.project=$project") ]]; then
                    echo "Executor ausente com contêineres ativos. Use start.sh para recuperar antes de parar." >&2
                    exit 1
                fi
            fi
            echo "Plataforma já encerrada."
            exit 0
        fi
        kill -TERM "$pid"
        for ((check=0; check<150; check++)); do
            if ! running; then echo "Plataforma local encerrada."; exit 0; fi
            sleep 1
        done
        echo "A restauração ainda está em andamento. Consulte runner.log no workspace." >&2
        exit 1
        ;;
    *) echo "Use start ou stop." >&2; exit 2 ;;
esac
