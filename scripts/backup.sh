#!/usr/bin/env bash
set -euo pipefail
umask 077
mode=${1:-}
archive=${2:-}
if [[ -z "$archive" || ( "$mode" != backup && "$mode" != restore && "$mode" != restore-fixed ) ]]; then
  printf 'Uso: bash scripts/backup.sh backup|restore|restore-fixed arquivo.tar.gz\n' >&2
  exit 2
fi
archive=$(realpath -m -- "$archive")
cd "$(dirname "$0")/.."
active=$(docker compose ps --services)
if [[ -n "$active" ]]; then
  printf 'Pare os serviços deste projeto com docker compose stop antes de continuar.\n' >&2
  exit 1
fi

snapshot() {
  docker compose run --rm --no-deps -T media-manager python -m app.backup "$1"
}

hash() {
  sha256sum < "$1" | cut -d ' ' -f1
}

if [[ "$mode" == backup ]]; then
  if [[ -e "$archive" || -L "$archive" || -e "$archive.sha256" || -L "$archive.sha256" ]]; then
    printf 'Backup ou checksum já existe. Escolha outro destino.\n' >&2
    exit 1
  fi
  tmp=$(mktemp -- "$archive.tmp.XXXXXX")
  checksum="$tmp.sha256"
  trap 'rm -f -- "$tmp" "$checksum"' EXIT
  snapshot export > "$tmp"
  hash "$tmp" > "$checksum"
  ln -T -- "$checksum" "$archive.sha256"
  if ! ln -T -- "$tmp" "$archive"; then
    rm -- "$archive.sha256"
    exit 1
  fi
  printf 'Backup criado. SHA-256: %s\n' "$(cat "$checksum")"
else
  stored=$(cat "$archive.sha256")
  if [[ "$stored" != "$(hash "$archive")" ]]; then
    printf 'SHA-256 do arquivo diverge do registrado. Restauração cancelada.\n' >&2
    exit 1
  fi
  if [[ "$mode" == restore-fixed ]]; then
    snapshot import-fixed < "$archive"
  else
    snapshot import < "$archive"
  fi
  printf 'Backup restaurado e verificado. Inicie o Compose.\n'
fi
