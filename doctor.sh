#!/usr/bin/env bash
set -euo pipefail
root=$(cd -- "$(dirname -- "$0")" && pwd)
if ! command -v python3 >/dev/null; then
    case "${1:-}" in
        -h|--help) echo 'Uso: ./doctor.sh [--origin]'; exit 0 ;;
    esac
    echo '[ERRO] Python 3 ausente. No Debian/Ubuntu use ./install.sh --install-deps.' >&2
    exit 1
fi
exec python3 -B "$root/scripts/setup.py" doctor "$@"
