#!/usr/bin/env bash
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
root=$PWD
export ABR_EVIDENCE
ABR_EVIDENCE=$(realpath -m -- "$1")
mkdir -- "$ABR_EVIDENCE"
export ABR_WORK
ABR_WORK=$(mktemp -d /tmp/minicdn-abr.XXXXXX)
suffix=$(python3 -c 'import secrets; print(secrets.token_hex(4))')
legacy="minicdn-abr-$suffix-before"
lab="minicdn-abr-$suffix-main"
restore="minicdn-abr-$suffix-restore"
downgrade="minicdn-abr-$suffix-rollback"
rejected="minicdn-abr-$suffix-rejection"
edges="minicdn-abr-$suffix-edges"
legacy_commit=b0279737204369141b1cd47b307d5b743de69850
if ! git cat-file -e "$legacy_commit^{commit}" 2>/dev/null; then
    legacy_commit=8ab63ec2d66655de53527d8e66a2978c030ccf41
fi
artifacts="$root/backups/minicdn-abr-$suffix"
projects=("$legacy" "$lab" "$restore" "$downgrade" "$rejected" "$edges")
resources="$ABR_EVIDENCE/resources.txt"
exec 3>&1
exec > "$ABR_EVIDENCE/run.txt" 2>&1

bounded() { timeout -k 4s "$@"; }
list_active() { bounded 15s docker ps --format '{{.Names}}' "$@"; }
stop_owned() {
    local project="$1" names name
    names=$(list_active --filter "label=com.docker.compose.project=$project") || return 1
    while IFS= read -r name; do
        [[ -z "$name" ]] && continue
        bounded 18s docker stop -t 6 "$name" >/dev/null || return 1
    done <<< "$names"
}
cleanup() {
    local status=$? project residual name phase_pids
    trap - EXIT
    trap '' HUP INT TERM
    set +e
    echo "Inventário final:" >> "$resources"
    for project in "${projects[@]}"; do
        stop_owned "$project" || status=1
        {
            echo "$project"
            bounded 12s docker ps -a --filter "label=com.docker.compose.project=$project" \
                --format '{{.Names}} {{.Status}}' || status=1
            bounded 12s docker volume ls --filter "label=com.docker.compose.project=$project" \
                --format 'Volume preservado: {{.Name}}' || status=1
        } >> "$resources"
        residual=$(list_active --filter "label=com.docker.compose.project=$project") || status=1
        [[ -z "$residual" ]] || { printf 'Ativos residuais: %s\n' "$residual" >> "$resources"; status=1; }
        for name in $(bounded 12s docker ps -a --filter "label=com.docker.compose.project=$project" \
                      --format '{{.Names}}'); do
            bounded 20s docker logs --tail 180 "$name" 2>&1 |
                sed -E 's/"remote_addr":"[^"]*"/"remote_addr":"[redigido]"/g; s/client: [^,]+/client: [redigido]/g' \
                    > "$ABR_EVIDENCE/$name.log"
        done
    done
    echo "Contêineres ativos (Docker local, todos os projetos): $(list_active | wc -l)" >> "$resources"
    phase_pids=$(ps -eo pid,args | awk -v path="$ABR_WORK" 'index($0,path) && $0 !~ /awk/ { print $1 }')
    printf 'Processos Linux associados ao diretório temporário: %s\n' "${phase_pids:-0}" >> "$resources"
    [[ -z "$phase_pids" ]] || status=1
    printf 'Backups sintéticos locais preservados em backups/%s/ (ignorados pelo Git).\n' "${artifacts##*/}" >> "$resources"
    find "$ABR_WORK" -depth -delete
    tail -25 "$ABR_EVIDENCE/run.txt" >&3
    cat "$resources" >&3
    exit "$status"
}
trap cleanup EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM
{
    printf 'Início UTC %s\n' "$(date -u +%FT%TZ)"
    echo "Ativos Docker antes: $(list_active | wc -l)"
    echo 'Processos temporários associados ao diretório criado: 0'
} > "$resources"

unset ADMIN_PASSWORD ADMIN_USER BIND_IP ORIGIN_PORT ORIGIN_URL MANAGER_PORT MANAGER_URL PORTAL_ORIGIN \
    EDGE_UPSTREAM EDGE_PLAYER_ORIGIN EDGE1_PORT EDGE2_PORT EDGE_CACHE_MODE EDGE_CACHE_LOCK EDGE_CACHE_STALE \
    EDGE_CACHE_SIZE EDGE_CACHE_INACTIVE FFMPEG_THREADS PROCESS_TIMEOUT_SECONDS JOB_CONCURRENCY \
    MAX_PENDING_JOBS MIN_FREE_MIB MAX_DURATION_SECONDS MAX_UPLOAD_MIB UPLOAD_TIMEOUT_SECONDS
export COMPOSE_ENV_FILES="$ABR_WORK/lab.env" COMPOSE_PROJECT_NAME COMPOSE_FILE
export CATALOG_TEST_PASSWORD
CATALOG_TEST_PASSWORD=$(python3 -c 'import secrets; print(secrets.token_hex(24))')
export PYTHONDONTWRITEBYTECODE=1 MINICDN_TEST_EXCLUSIVE=1
cat > "$COMPOSE_ENV_FILES" <<ENV
ADMIN_PASSWORD=$CATALOG_TEST_PASSWORD
ADMIN_USER=admin
BIND_IP=127.0.0.1
ORIGIN_PORT=47080
MANAGER_PORT=47083
ORIGIN_URL=http://127.0.0.1:47089
MANAGER_URL=http://127.0.0.1:47083
PORTAL_ORIGIN=http://127.0.0.1:8090
MAX_UPLOAD_MIB=16
ENV

export EDGE_UPSTREAM=http://origin EDGE_PLAYER_ORIGIN=http://127.0.0.1:47083 EDGE1_PORT=47181 EDGE2_PORT=47182
mkdir -p -- "$artifacts" "$ABR_WORK/old"
git archive "$legacy_commit" compose.yml origin tests/compose.phase04_1.yml tests/catalog-proxy.conf media-manager |
    tar -xp -C "$ABR_WORK/old"
old_compose="$ABR_WORK/old/compose.yml:$ABR_WORK/old/tests/compose.phase04_1.yml"
new_compose="$root/compose.yml:$root/tests/compose.phase04_1.yml"
network="${ABR_TEST_NETWORK:-${legacy}_default}"
if [[ -n "${ABR_TEST_NETWORK:-}" ]]; then
    label=$(bounded 12s docker network inspect --format '{{index .Labels "com.docker.compose.project"}}' "$network")
    endpoints=$(bounded 12s docker network inspect --format '{{len .Containers}}' "$network")
    if [[ ! "$label" =~ ^minicdn-abr-[0-9a-f]{8}-(main|before)$ || "$endpoints" != 0 ]]; then
        echo 'ABR_TEST_NETWORK exige rede exclusiva de um laboratório ABR parado.'
        exit 1
    fi
fi
cat > "$ABR_WORK/shared.yml" <<YAML
networks:
  default:
    external: true
    name: $network
YAML
old_shared="$old_compose:$ABR_WORK/shared.yml"
new_compose="$new_compose:$ABR_WORK/shared.yml"
dc() { bounded 125s docker compose "$@" </dev/null; }
in_project() { export COMPOSE_PROJECT_NAME="$1" COMPOSE_FILE="$2"; }
backup() { bounded 90s bash "$root/scripts/backup.sh" "$@"; }
start_services() {
    # O proxy do laboratório resolve os upstreams no início.
    dc up -d --wait --wait-timeout 45 "$@" media-manager origin
    dc up -d --wait --wait-timeout 30 catalog-proxy
}
http() { bounded 180s python3 -u tests/abr_http.py "$1"; }
make_source() {
    local name=$1 size=$2 duration=$3
    shift 3
    bounded 45s ffmpeg -nostdin -v error -f lavfi -i "testsrc2=s=$size:r=30" "$@" \
        -t "$duration" -c:v libx264 -threads:v 1 -preset ultrafast -pix_fmt yuv420p \
        -movflags +faststart "$ABR_WORK/$name.mp4"
}
echo "Revisão pré-ABR: $legacy_commit"
bounded 15s docker version --format 'Docker CLI {{.Client.Version}} Engine {{.Server.Version}}'
bounded 15s docker compose version
make_source full 1280x720 8.4 -f lavfi -i sine=f=440 -c:a aac
make_source low 800x450 3.2 -f lavfi -i sine=f=440 -c:a aac
make_source small 800x450 4.5
bounded 45s ffmpeg -nostdin -v error -f lavfi -i color=size=800x450:rate=30:color=blue \
    -t 10.5 -c:v libx264 -threads:v 1 -preset ultrafast -pix_fmt yuv420p -movflags +faststart "$ABR_WORK/boundary.mp4"
chmod a+r -- "$ABR_WORK/full.mp4" "$ABR_WORK/boundary.mp4"

if [[ -n "${ABR_TEST_NETWORK:-}" ]]; then
    in_project "$legacy" "$old_shared"
else
    in_project "$legacy" "$old_compose"
fi
dc build media-manager
start_services
http legacy
dc stop -t 6
backup backup "$artifacts/fixed.tar.gz"

in_project "$lab" "$new_compose"
dc build media-manager
backup restore "$artifacts/fixed.tar.gz"
start_services
dc exec -T origin nginx -t
dc exec -T media-manager ffmpeg -version | head -1
dc exec -T media-manager python -c 'import sqlite3,sys; v=sqlite3.connect("/state/catalog.sqlite3").execute("PRAGMA user_version").fetchone()[0]; assert v==1; print("B01",sys.version.split()[0],sqlite3.sqlite_version,"schema",v)'
dc exec -T media-manager sh -c 'cat /sys/fs/cgroup/cpu.max /sys/fs/cgroup/memory.max /sys/fs/cgroup/pids.max'
container=$(dc ps -q media-manager)
image=$(bounded 15s docker inspect --format '{{.Image}}' "$container")

cat > "$ABR_WORK/edges.yml" <<YAML
services:
  edge1:
    restart: "no"
  edge2:
    restart: "no"
networks:
  default:
    external: true
    name: $network
YAML
edge_compose="$root/compose.edges.yml:$ABR_WORK/edges.yml"
in_project "$edges" "$edge_compose"
dc config --quiet
dc up -d --wait --wait-timeout 45
dc exec -T edge1 nginx -t
in_project "$lab" "$new_compose"
http mixed
dc exec -T media-manager sh -c 'printf "memory.peak bytes "; cat /sys/fs/cgroup/memory.peak; cat /sys/fs/cgroup/cpu.stat'
if [[ -n "${ABR_NODE:-}" ]]; then
    bounded 65s bash tests/run-browser-abr.sh "$ABR_WORK/primary_path" "$ABR_EVIDENCE" || browser_failed=1
else
    echo 'Troca real no navegador NÃO EXECUTADA (ABR_NODE não configurado).'
fi

dc stop -t 6 media-manager
http offline
dc stop -t 6 catalog-proxy
# Exercita o upstream TLS no mesmo Origin local e mantém o namespace HTTP separado.
bounded 20s openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj /CN=fixture \
    -addext subjectAltName=DNS:fixture -keyout "$ABR_WORK/tls.key" -out "$ABR_WORK/tls.crt" \
    > "$ABR_EVIDENCE/tls-setup.txt" 2>&1
cat > "$ABR_WORK/tls.conf" <<'NGINX'
server {
    listen 443 ssl;
    ssl_certificate /run/tls.crt;
    ssl_certificate_key /run/tls.key;
    location / { proxy_pass http://origin; }
}
NGINX
cat > "$ABR_WORK/tls.yml" <<YAML
services:
  fixture:
    image: nginx:1.30.8-alpine@sha256:8eb04fe3b385090e9aa02961f77398ad09b6bf33ab07f6669a5bb7acce22c0d3
    restart: "no"
    volumes:
      - $ABR_WORK/tls.conf:/etc/nginx/conf.d/default.conf:ro
      - $ABR_WORK/tls.crt:/run/tls.crt:ro
      - $ABR_WORK/tls.key:/run/tls.key:ro
    networks:
      default:
        aliases: [wrong-fixture]
YAML
in_project "$edges" "$edge_compose:$ABR_WORK/tls.yml"
dc stop -t 6 edge2
dc up -d fixture
export EDGE_UPSTREAM=https://fixture
dc up -d --wait --wait-timeout 35 edge1
ABR_TLS_CODE=502 http tls
cat > "$ABR_WORK/trust.yml" <<YAML
services:
  edge1:
    volumes:
      - $ABR_WORK/tls.crt:/etc/ssl/certs/ca-certificates.crt:ro
YAML
export COMPOSE_FILE="$COMPOSE_FILE:$ABR_WORK/trust.yml"
dc up -d --wait --wait-timeout 35 edge1
http tls
export EDGE_UPSTREAM=https://wrong-fixture
dc up -d --wait --wait-timeout 35 edge1
ABR_TLS_CODE=502 http tls
dc stop -t 6
in_project "$lab" "$new_compose"
dc stop -t 6
backup backup "$artifacts/mixed.tar.gz"

unit_container="minicdn-abr-$suffix-unit"
unit() {
    bounded 80s docker run --rm --name "$unit_container" --label "com.docker.compose.project=$lab" \
        --network none --cpus 1 --memory 768m --pids-limit 96 \
        -v "$root/tests:/tests:ro" -v "$ABR_WORK/full.mp4:/fixture.mp4:ro" \
        -v "$ABR_WORK/boundary.mp4:/boundary.mp4:ro" "$@"
}
unit "$image" python -m unittest discover -s /tests -p 'test_recovery.py'
unit --tmpfs /probe:rw,size=64m,mode=1777 -e ABR_FAILURE_FIXTURE=/boundary.mp4 \
    -e ABR_BOUNDARY_FIXTURE=/boundary.mp4 "$image" python -m unittest discover -s /tests -p 'test_abr.py'
unit -e ABR_FAILURE_FIXTURE=/fixture.mp4 -e ABR_FAILURE_MODE=disk -e PYTHONPATH=/opt/minicdn "$image" \
    python /tests/test_abr.py AdaptiveRecoveryTests.test_stop_and_enospc_during_a_real_job
unit --tmpfs /probe:rw,size=1m,mode=1777 -e PYTHONPATH=/opt/minicdn "$image" python /tests/disk_pressure.py


in_project "$restore" "$new_compose"
dc build media-manager
backup restore "$artifacts/mixed.tar.gz"
start_services
http restored
dc stop -t 6

in_project "$rejected" "$new_compose"
dc build media-manager
if backup restore-fixed "$artifacts/mixed.tar.gz" > "$ABR_EVIDENCE/rollback-rejected.txt" 2>&1; then
    echo 'Erro: rollback aceitou arquivo ABR.'
    exit 1
fi
grep -q 'Versão do catálogo incompatível' "$ABR_EVIDENCE/rollback-rejected.txt"
echo 'B05 rollback recusou backup misto antes da ativação.'

in_project "$downgrade" "$new_compose"
dc build media-manager
backup restore-fixed "$artifacts/fixed.tar.gz"
in_project "$downgrade" "$old_shared"
start_services --build
http migrate
dc stop -t 6
echo 'B05 rollback isolado executou o Manager antigo somente em volumes novos com snapshot pré-ABR.'

[[ "${browser_failed:-0}" == 0 ]] || exit 1
echo 'Encerramento normal da validação.'
