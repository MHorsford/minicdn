#!/usr/bin/env bash
set -euo pipefail
repo=$(cd "$(dirname "$0")/.." && pwd)
cd "$repo"
work=${MINICDN_WORKSPACE:-"$HOME/.local/state/minicdn/platform-wan"}
port=${MINICDN_PORTAL_PORT:-8090}
op=${1:-}
if [[ "$op" == start && ${2:-} == --help ]]; then
    echo 'Uso: ./start.sh [--rebuild] [(--public|--public-direct) [--public-lab]]'
    exit 0
fi
rebuild=0
public_mode=0
public_direct=0
public_lab=0
if [[ "$op" == start ]]; then
    shift
    for arg in "$@"; do
        case "$arg" in
            --rebuild) rebuild=1 ;;
            --public) public_mode=1 ;;
            --public-direct) public_mode=1; public_direct=1 ;;
            --public-lab) public_lab=1 ;;
            *) echo "Parâmetro desconhecido: $arg" >&2; exit 2 ;;
        esac
    done
    if ((public_lab && !public_mode)); then
        echo 'Use --public-lab juntamente com --public.' >&2
        exit 2
    fi
elif [[ "$op" != stop || $# != 1 ]]; then
    echo 'Use ./start.sh [--rebuild] [(--public|--public-direct) [--public-lab]] ou ./stop.sh.' >&2
    exit 2
fi
if ((public_mode)); then
    [[ "$port" == 8090 ]] || { echo 'Modo público requer porta 8090.' >&2; exit 1; }
    (( EUID != 0 )) || { echo 'Execute o modo público como seu usuário WSL, sem sudo.' >&2; exit 1; }
    for command in nginx ngrok openssl; do
        command -v "$command" >/dev/null || { echo "Modo público: instale $command no WSL." >&2; exit 1; }
    done
fi
for command in python3 mkdir realpath flock; do
    command -v "$command" >/dev/null || { echo "Ferramenta ausente: $command. Consulte ./install.sh --install-deps." >&2; exit 1; }
done
python3 -B -c 'import sys; sys.exit(sys.version_info < (3, 11))' || { echo 'Use Python 3.11 ou superior.' >&2; exit 1; }
export DOCKER_HOST=unix:///var/run/docker.sock
unset DOCKER_CONTEXT DOCKER_TLS DOCKER_TLS_VERIFY DOCKER_CERT_PATH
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

start_gateway() {
    if ((public_mode)); then
        local -a args=(start "$work" --port "$port")
        if ((public_lab)); then args+=(--lab); fi
        MINICDN_PUBLIC_DIRECT="$public_direct" python3 -B public/gateway.py "${args[@]}" 9>&-
    fi
}

stop_gateway() {
    if [[ -d "$work/public-access" ]]; then
        python3 -B public/gateway.py stop "$work" 9>&-
    fi
}

case "$op" in
    start)
        if ((!public_mode)); then stop_gateway; fi
        if running; then
            ((!rebuild)) || { echo 'Pare com ./stop.sh antes de solicitar uma reconstrução.' >&2; exit 1; }
            printf 'Runner já iniciado. Portal local em http://127.0.0.1:%s\n' "$port"
            if ((public_mode)) && [[ ! -f "$work/build-key" || $(<"$work/build-key") != "$(python3 -B scripts/setup.py build-key)" ]]; then
                echo 'A versão do Portal em execução é anterior ao checkout. Use ./stop.sh e inicie novamente.' >&2
                exit 1
            fi
            start_gateway
            exit 0
        fi
        python3 -B scripts/setup.py doctor || { echo 'Corrija os requisitos acima e execute ./doctor.sh.' >&2; exit 1; }
        origin=$(python3 -B scripts/setup.py read-origin)
        if [[ ! -f "$work/workspace.json" ]]; then
            echo 'Primeira execução: criando o workspace e preparando os serviços.'
            python3 -B scripts/experiment.py init "$work" --wan-origin "$origin" --portal-port "$port" >/dev/null
        fi
        build_key=$(python3 -B scripts/setup.py build-key)
        project=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["project"])' "$work/workspace.json")
        build=()
        if ((!rebuild)) && [[ -f "$work/build-key" && $(<"$work/build-key") = "$build_key" ]] &&
            docker image inspect "$project-portal:latest" "$project-generator:latest" >/dev/null 2>&1; then
            build=(--no-build)
            echo 'Reutilizando as imagens locais da versão atual.'
        else
            echo 'Preparando imagens. O primeiro build ou uma atualização pode levar alguns minutos.'
        fi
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
        nohup python3 "$repo/scripts/experiment.py" serve "$work" --netem --recover "${build[@]}" \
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
                printf '%s\n' "$build_key" > "$work/build-key"
                printf 'Portal local em http://127.0.0.1:%s\n' "$port"
                start_gateway
                exit 0
            fi
            sleep 1
        done
        if running; then kill -TERM "$pid"; fi
        if (("${#legacy[@]}")); then timeout 55s docker start "${legacy[@]}" >/dev/null || true; fi
        echo "O Runner não confirmou a disponibilidade. Use ./doctor.sh e consulte runner.log no workspace." >&2
        tail -n "+$first_line" "$log" | tail -n 12 >&2
        exit 1
        ;;
    stop)
        stop_gateway
        if ! running; then
            if [[ -f "$work/workspace.json" ]]; then
                project=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["project"])' "$work/workspace.json")
                containers=$(docker ps -q --filter "label=com.docker.compose.project=$project") || {
                    echo 'O daemon Docker não respondeu. Use ./doctor.sh para diagnosticar.' >&2; exit 1;
                }
                if [[ -n "$containers" ]]; then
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
