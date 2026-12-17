#!/usr/bin/env bash
set -euo pipefail
exec 3>&1
umask 077
cd "$(dirname "$0")/.."
run=$(realpath -m -- "${1:?Informe um diretório novo de evidências}")
mkdir -- "$run"
work=$(mktemp -d)
suffix=$(python3 -c 'import secrets; print(secrets.token_hex(4))')
project="minicdn-phase04-1-$suffix"
unset ADMIN_PASSWORD ADMIN_USER BIND_IP ORIGIN_PORT ORIGIN_URL MANAGER_PORT MANAGER_URL PORTAL_ORIGIN
export COMPOSE_PROJECT_NAME=$project
export COMPOSE_FILE="$PWD/compose.yml:$PWD/tests/compose.phase04_1.yml"
export COMPOSE_ENV_FILES="$work/lab.env"
export PYTHONDONTWRITEBYTECODE=1
export CATALOG_TEST_PASSWORD
CATALOG_TEST_PASSWORD=$(python3 -c 'import secrets; print(secrets.token_hex(24))')
cat > "$COMPOSE_ENV_FILES" <<ENV
ADMIN_PASSWORD=$CATALOG_TEST_PASSWORD
ADMIN_USER=admin
BIND_IP=127.0.0.1
ORIGIN_PORT=47080
MANAGER_PORT=47083
ORIGIN_URL=http://127.0.0.1:47089
MANAGER_URL=http://127.0.0.1:47083
PORTAL_ORIGIN=http://127.0.0.1:8090
ENV

bounded() { timeout -k 3s "$@"; }
inventory() {
    bounded 12s docker ps --filter "label=com.docker.compose.project=$project" --format '{{.Names}}'
}
cleanup() {
    local result=$? active name id
    trap - EXIT
    trap '' HUP INT TERM
    set +e
    bounded 35s docker compose stop -t 5
    if ! active=$(inventory); then
        echo "Não foi possível confirmar a parada de $project." | tee -a "$run/resources.txt"
        result=1
    elif [[ -n "$active" ]]; then
        while read -r name; do
            id=$(bounded 8s docker inspect --format '{{index .Config.Labels "com.docker.compose.project"}}' "$name")
            [[ "$id" == "$project" ]] && bounded 10s docker kill "$name"
        done <<< "$active"
    fi
    {
        echo "Projeto exclusivo: $project"
        echo "Contêineres preservados e respectivos estados:"
        bounded 12s docker compose ps -a --format '{{.Name}} {{.Status}}'
        echo "Volumes preservados:"
        bounded 12s docker volume ls --filter "label=com.docker.compose.project=$project" --format '{{.Name}}'
        if active=$(inventory) && [[ -z "$active" ]]; then
            echo 'Contêineres de teste em execução: 0'
        else
            printf 'Inventário residual não confirmado ou ativo: %s\n' "$active"
            result=1
        fi
    } >> "$run/resources.txt"
    cat "$run/resources.txt" >&3
    bounded 20s docker compose cp catalog-proxy:/var/log/nginx/minicdn-catalog-access.log "$run/proxy-catalog.jsonl" >/dev/null 2>&1
    bounded 15s docker compose logs --no-color media-manager origin catalog-proxy > "$run/services.txt" 2>&1
    if ! active=$(inventory) || [[ -n "$active" ]]; then result=1; fi
    rm -f -- "$COMPOSE_ENV_FILES"
    rmdir -- "$work"
    cat "$run/run.txt" >&3
    exit "$result"
}
trap cleanup EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM

{
    date -u '+%FT%TZ'
    bounded 15s docker version --format 'Docker CLI {{.Client.Version}} Engine {{.Server.Version}}'
    bounded 15s docker compose version
    bounded 20s docker compose config --quiet
    bounded 210s docker compose build media-manager
    bounded 90s docker compose up -d --wait --wait-timeout 55
    bounded 20s docker compose exec -T catalog-proxy nginx -t
    bounded 20s docker compose exec -T origin nginx -t
    bounded 180s python3 -u tests/catalog_http.py
} > "$run/run.txt" 2>&1
