#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
mode=${1:-audio}
out=${2:-}
case "$mode" in
  audio) sound=(-f lavfi -i sine=frequency=440:sample_rate=48000 -c:a aac -b:a 96k) ;;
  silent) sound=(-an) ;;
  *) printf 'Uso: bash scripts/generate-demo.sh [audio|silent] [arquivo.mp4]\n' >&2; exit 2 ;;
esac

generate() {
  docker compose exec -T media-manager ffmpeg -nostdin -hide_banner -loglevel error \
    -f lavfi -i testsrc2=size=640x360:rate=30 "${sound[@]}" -t 8 \
    -c:v libx264 -threads:v 1 -filter_threads 1 -pix_fmt yuv420p -preset ultrafast \
    -b:v 900k -maxrate 900k -bufsize 900k \
    -movflags +frag_keyframe+empty_moov -f mp4 pipe:1
}

if [[ -z "$out" ]]; then
  generate
else
  (set -o noclobber; generate > "$out")
  printf 'Vídeo sintético criado em %s\n' "$out"
fi
