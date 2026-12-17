#!/usr/bin/env bash
set -euo pipefail
root=$(cd -- "$(dirname -- "$0")" && pwd)
cd "$root"
origin=
deps=0
engine=0
check=0
while (($#)); do
    case "$1" in
        -h|--help)
            printf '%s\n' 'Uso: ./install.sh [--origin URL] [--install-deps] [--install-engine]' \
                '     ./install.sh --check' \
                'Configura a MiniCDN sem iniciar os serviços do projeto.'
            exit 0 ;;
        --origin)
            (($# >= 2)) && [[ $2 != --* && -n $2 ]] || { echo 'Informe a URL depois de --origin.' >&2; exit 2; }
            origin=$2; shift ;;
        --install-deps) deps=1 ;;
        --install-engine) engine=1 ;;
        --check) check=1 ;;
        *) echo 'Opção desconhecida. Use ./install.sh --help.' >&2; exit 2 ;;
    esac
    shift
done
if ((check)); then
    if [[ -n $origin ]] || ((deps || engine)); then
        echo '--check deve ser usado sozinho.' >&2; exit 2
    fi
    exec bash "$root/doctor.sh"
fi
(( EUID != 0 )) || { echo 'Execute como usuário normal no Linux.' >&2; exit 1; }
if ((deps)); then
    . /etc/os-release
    [[ ${ID:-} == debian || ${ID:-} == ubuntu ]] || { echo 'Use o gerenciador de pacotes da distribuição.' >&2; exit 1; }
    packages=()
    for entry in python3:python3 git:git ss:iproute2 ip:iproute2 flock:util-linux timeout:coreutils; do
        if ! command -v "${entry%%:*}" >/dev/null && [[ " ${packages[*]} " != *" ${entry#*:} "* ]]; then
            packages+=("${entry#*:}")
        fi
    done
    if (("${#packages[@]}")); then
        echo "Pacotes de operação selecionados: ${packages[*]}"
        sudo apt-get update
        sudo apt-get install -- "${packages[@]}"
    else
        echo '[OK] Pacotes de operação já instalados.'
    fi
fi
if ((engine)); then
    if command -v docker >/dev/null || command -v docker.exe >/dev/null || [[ -d /mnt/wsl/docker-desktop ]]; then
        echo '[AVISO] Docker ou integração Desktop detectados. A instalação existente será preservada.'
    else
        bash "$root/scripts/install-docker-wsl.sh"
    fi
fi
command -v python3 >/dev/null || { echo '[ERRO] Python 3 ausente. Use ./install.sh --install-deps no Debian/Ubuntu.' >&2; exit 1; }
python3 -B -c 'import sys; sys.exit(sys.version_info < (3, 11))' || { echo '[ERRO] Use Python 3.11 ou superior.' >&2; exit 1; }
if [[ -z $origin && -z ${MINICDN_WAN_ORIGIN:-} && ! -e .env.edges && -t 0 ]]; then
    read -r -p 'Origin HTTPS autorizado pela equipe, sem caminho: ' origin
fi
args=()
[[ -z $origin ]] || args=(--origin "$origin")
python3 -B scripts/setup.py configure "${args[@]}"
if bash "$root/doctor.sh"; then
    printf '%s\n' '[OK] Pré-requisitos verificados.' 'Inicie com ./start.sh e diagnostique com ./doctor.sh.'
else
    echo '[ERRO] Há requisitos pendentes. Corrija os erros acima e rode ./install.sh novamente.' >&2
    exit 1
fi
