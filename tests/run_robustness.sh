#!/usr/bin/env bash
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
[[ "${MINICDN_TEST_EXCLUSIVE:-}" == 1 ]] || {
  printf 'Use MINICDN_TEST_EXCLUSIVE=1 com portas livres e dados sintéticos.\n' >&2
  exit 2
}
run=$(realpath -m -- "${1:?Informe o diretório novo de evidências}")
if [[ -e "$run" ]]; then
  printf 'Escolha um diretório de evidências novo.\n' >&2
  exit 2
fi
mkdir -p "$run"
work=$(mktemp -d /tmp/minicdn-phase01-1.XXXXXX)
suffix=$(python3 -c 'import secrets; print(secrets.token_hex(3))')
origin="minicdn-phase01-1-$suffix"
restored="$origin-restored"
broken="$origin-incomplete"
image="${MINICDN_TEST_IMAGE:-minicdn-phase01-1-validation:local}"
unset ADMIN_USER ADMIN_PASSWORD BIND_IP ORIGIN_PORT MANAGER_PORT ORIGIN_URL MANAGER_URL MAX_UPLOAD_MIB MAX_PENDING_JOBS
password=$(python3 -c 'import secrets; print(secrets.token_hex(24))')
export PYTHONDONTWRITEBYTECODE=1
write_env() {
  local dest=$1 origin_port=$2 admin_port=$3
  printf '%s\n' "ADMIN_USER=admin" "ADMIN_PASSWORD=$password" "BIND_IP=127.0.0.1" \
    "ORIGIN_PORT=$origin_port" "MANAGER_PORT=$admin_port" \
    "ORIGIN_URL=http://127.0.0.1:$origin_port" "MANAGER_URL=http://127.0.0.1:$admin_port" \
    "MAX_UPLOAD_MIB=2" "MAX_PENDING_JOBS=2" > "$dest"
}

write_env "$work/origin.env" 48180 48183
write_env "$work/restored.env" 48280 48283
write_env "$work/incomplete.env" 48380 48383
cpu=$(docker run --rm --network none "$image" python -c 'import os; print(min(os.sched_getaffinity(0)))')
cat > "$work/limits.yml" <<EOF
services:
  origin:
    cpuset: "$cpu"
  media-manager:
    cpuset: "$cpu"
EOF
export COMPOSE_FILE="$PWD/compose.yml:$work/limits.yml"

select_project() {
  export COMPOSE_PROJECT_NAME=$1 COMPOSE_ENV_FILES=$2
}

stop_test_projects() {
  for group in origin restored incomplete; do
    case "$group" in
      origin) select_project "$origin" "$work/$group.env" ;;
      restored) select_project "$restored" "$work/$group.env" ;;
      incomplete) select_project "$broken" "$work/$group.env" ;;
    esac
    docker compose stop >/dev/null 2>&1 || true
  done
}
trap stop_test_projects EXIT
exec > >(tee "$run/run.txt") 2>&1

for project in "$origin" "$restored" "$broken"; do
  docker image tag "$image" "$project-media-manager:latest"
done

echo "Projeto inicial de laboratório: $origin · núcleo compartilhado $cpu."
docker run --rm --network none --env PYTHONPATH=/opt/minicdn \
    --mount "type=bind,src=$PWD/tests/test_recovery.py,dst=/tmp/test_recovery.py,readonly" \
    "$image" python -u /tmp/test_recovery.py -v 2>&1 | tee "$run/units.txt"

docker run --rm --network none --env PYTHONPATH=/opt/minicdn --tmpfs /probe:rw,size=1m,mode=1777 \
    --mount "type=bind,src=$PWD/tests/disk_pressure.py,dst=/tmp/disk_pressure.py,readonly" \
    "$image" python -u /tmp/disk_pressure.py | tee "$run/disk.txt"

select_project "$origin" "$work/origin.env"
ADMIN_PASSWORD= docker compose config --quiet origin
ADMIN_PASSWORD= docker compose up -d --wait origin
[[ "$(docker compose ps --services --status running)" == origin ]]
curl -fsS http://127.0.0.1:48180/healthz
[[ "$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:48180/videos/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa/bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb/index.m3u8")" == 404 ]]
echo "Origin saudável em volume novo, sem credencial e sem Manager."

docker compose up -d --no-build --wait media-manager
for service in origin media-manager; do
  id=$(docker compose ps -q "$service")
  docker inspect "$id" --format '{{.Name}} CPU set={{.HostConfig.CpusetCpus}} quota={{.HostConfig.NanoCpus}} RAM={{.HostConfig.Memory}} log={{.HostConfig.LogConfig.Type}}'
done | tee "$run/limits.txt"
python3 -u tests/robustness.py seed "$run/corpus.json" | tee "$run/publish.txt"
if bash scripts/backup.sh backup "$work/online.tar.gz"; then
  echo "Backup online não deveria ser aceito."
  exit 1
fi
if docker compose run --rm --no-deps -T media-manager python -m app.backup export >/dev/null 2>"$run/lock.txt"; then
  echo "Segundo acesso ao estado não deveria ser aceito."
  exit 1
fi
grep -q 'RuntimeError' "$run/lock.txt"
echo "Backup online e segundo acesso à trava recusados."

docker compose stop
mkdir "$work/copy"
bash scripts/backup.sh backup "$work/corpus.tar.gz"
cp -- "$work/corpus.tar.gz" "$work/corpus.tar.gz.sha256" "$work/copy/"
test "$(sha256sum < "$work/copy/corpus.tar.gz" | cut -d ' ' -f1)" = "$(cat "$work/copy/corpus.tar.gz.sha256")"
echo "Backup externo confirmado fora dos volumes Docker."

ADMIN_PASSWORD= docker compose up -d --no-build --wait origin
python3 -u tests/robustness.py origin "$run/corpus.json" http://127.0.0.1:48180
ADMIN_PASSWORD= docker compose restart origin
for _ in {1..30}; do
  if curl -fsS http://127.0.0.1:48180/healthz >/dev/null 2>&1; then break; fi
  sleep 1
done
python3 -u tests/robustness.py origin "$run/corpus.json" http://127.0.0.1:48180
ADMIN_PASSWORD= docker compose up -d --force-recreate --wait origin
python3 -u tests/robustness.py origin "$run/corpus.json" http://127.0.0.1:48180
[[ "$(docker compose ps --services --status running)" == origin ]]
echo "R03.1 PASSOU · bootstrap sem Manager, restart e recriação independente."

# Falhas de checksum e conteúdo usam cópias sintéticas e um terceiro projeto.
select_project "$broken" "$work/incomplete.env"
cp -- "$work/corpus.tar.gz" "$work/corrupt.tar.gz"
cp -- "$work/corpus.tar.gz.sha256" "$work/corrupt.tar.gz.sha256"
printf 'alterado' >> "$work/corrupt.tar.gz"
if bash scripts/backup.sh restore "$work/corrupt.tar.gz"; then
  echo "Checksum inválido não deveria ser aceito."
  exit 1
fi
python3 - "$work/corpus.tar.gz" "$work/incomplete.tar.gz" <<'PY'
import sys
import tarfile
with tarfile.open(sys.argv[1], "r:gz") as source, tarfile.open(sys.argv[2], "w:gz") as target:
    removed = False
    for item in source:
        if item.name.startswith("media/public/videos/") and item.name.endswith(".ts") and not removed:
            removed = True
            continue
        target.addfile(item, source.extractfile(item) if item.isfile() else None)
    assert removed
PY
sha256sum < "$work/incomplete.tar.gz" | cut -d ' ' -f1 > "$work/incomplete.tar.gz.sha256"
if bash scripts/backup.sh restore "$work/incomplete.tar.gz"; then
  echo "Backup com HLS incompleto não deveria ser aceito."
  exit 1
fi
docker compose run --rm --no-deps -T media-manager python -c \
  'from pathlib import Path; assert Path("/state/.restore-incomplete").exists(); assert not any(Path("/media/public/videos").iterdir())'
echo "Restore incompleto deixou marcador, sem promoção de objetos."

select_project "$restored" "$work/restored.env"
bash scripts/backup.sh restore "$work/copy/corpus.tar.gz"
docker compose up -d --no-build --wait
python3 -u tests/robustness.py compare "$run/corpus.json"
echo "R05.1 PASSOU · cópia externa restaurada em volumes novos e verificada por hashes."
docker compose stop

select_project "$origin" "$work/origin.env"
docker compose build media-manager > "$work/rebuild.log" 2>&1 || { tail -n 36 "$work/rebuild.log"; exit 1; }
docker compose up -d --no-build --force-recreate --wait
python3 -u tests/robustness.py compare "$run/corpus.json"
echo "R04.1 PASSOU · build do Manager, recriação e comparação de catálogo e HLS."
python3 -u tests/robustness.py security
python3 -u tests/robustness.py concurrent
python3 -u tests/robustness.py interrupt
python3 -u tests/robustness.py recover
for service in origin media-manager; do
  docker compose exec -T "$service" sh -c 'cat /sys/fs/cgroup/memory.max /sys/fs/cgroup/memory.peak /sys/fs/cgroup/cpu.stat' </dev/null
done | tee "$run/resources.txt"
echo "R09.1 PASSOU · amostra sintética executada com um único núcleo compartilhado."
echo "Fim dos ensaios de integração da Fase 01.1."
