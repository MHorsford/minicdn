#!/usr/bin/env bash
set -euo pipefail

root=$(cd "$(dirname "$0")/.." && pwd)
if [[ $# != 3 || ( $1 != edge1 && $1 != edge2 ) || $3 != --confirm ]]; then
    echo 'Uso: bash scripts/reset-edge-cache.sh edge1|edge2 ARQUIVO_ENV --confirm' >&2
    exit 2
fi
edge=$1
env_file=$(realpath -e -- "$2")
compose=(docker compose -f "$root/compose.edges.yml" --env-file "$env_file")
container=$("${compose[@]}" ps -aq "$edge")
test -n "$container"
project=$(docker inspect --format '{{index .Config.Labels "com.docker.compose.project"}}' "$container")
volume=$(docker inspect --format '{{range .Mounts}}{{if and (eq .Destination "/var/cache/nginx") (eq .Type "volume")}}{{.Name}}{{end}}{{end}}' "$container")
test -n "$project" && test -n "$volume"
test "$(docker volume inspect --format '{{index .Labels "com.docker.compose.project"}}' "$volume")" = "$project"
test "$(docker volume inspect --format '{{index .Labels "com.docker.compose.volume"}}' "$volume")" = "${edge}_cache"
image=$(docker inspect --format '{{.Image}}' "$container")
printf 'Limpando somente %s, volume %s do projeto %s.\n' "$edge" "$volume" "$project"
"${compose[@]}" stop "$edge"
trap '"${compose[@]}" start "$edge"' EXIT
docker run --rm --network none --mount "type=volume,src=$volume,dst=/cache" \
    --entrypoint sh "$image" -ec 'rm -rf -- /cache/hls'
"${compose[@]}" start --wait "$edge"
trap - EXIT
