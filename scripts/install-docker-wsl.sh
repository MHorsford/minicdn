#!/usr/bin/env bash
set -euo pipefail

fail() {
    printf '%s\n' "$*" >&2
    exit 1
}

case "${1:-}" in
    -h|--help)
        printf '%s\n' "Uso: ./scripts/install-docker-wsl.sh" \
            "Prepara o Docker Engine nativo no Debian 12/13 com WSL2 e systemd." \
            "Execute como usuário normal com sudo. O APT pede confirmação para a instalação."
        exit 0
        ;;
    "") ;;
    *) fail "Opção desconhecida. Use --help." ;;
esac
(( $# == 0 )) || fail "Use --help para consultar a sintaxe."
(( EUID != 0 )) || fail "Execute com seu usuário normal. O script chama sudo onde necessário."

source /etc/os-release
[[ "$ID" == debian && "${VERSION_CODENAME:-}" =~ ^(bookworm|trixie)$ ]] ||
    fail "Este instalador atende Debian 12 (bookworm) e 13 (trixie)."
grep -qi 'wsl2\|microsoft-standard' /proc/sys/kernel/osrelease ||
    fail "Execute dentro do Debian no WSL2."
[[ $(cat /proc/1/comm) == systemd ]] ||
    fail "Ative systemd=true na seção [boot] de /etc/wsl.conf, reabra a distribuição e rode o script novamente."
[[ -z "${DOCKER_HOST:-}${DOCKER_CONTEXT:-}" ]] ||
    fail "Abra um terminal sem DOCKER_HOST e DOCKER_CONTEXT apontando para outro motor."

desktop_links=()
for dir in /usr/local/lib/docker/cli-plugins "${DOCKER_CONFIG:-$HOME/.docker}/cli-plugins"; do
    for link in "$dir"/docker-*; do
        [[ -L "$link" ]] || continue
        case "$(readlink -- "$link")" in
            /mnt/wsl/docker-desktop/*)
                [[ ! -e "$link" ]] ||
                    fail "Desative a integração do Docker Desktop para o Debian e feche o Docker Desktop antes de continuar."
                desktop_links+=("$link")
                ;;
        esac
    done
done

if command -v docker >/dev/null; then
    endpoint=$(docker context inspect --format '{{.Endpoints.docker.Host}}' 2>/dev/null || true)
    [[ -z "$endpoint" || "$endpoint" == unix:///var/run/docker.sock || "$endpoint" == unix:///run/docker.sock ]] ||
        fail "Selecione o contexto do motor local com docker context use default e execute novamente."
    # Não substituir um motor enquanto houver contêineres em execução.
    if systemctl is-active --quiet docker.service; then
        active=$(sudo docker --host unix:///var/run/docker.sock ps -q)
        [[ -z "$active" ]] || fail "Encerre os contêineres ativos antes de instalar ou substituir o Docker Engine."
    fi
fi

[[ -t 0 ]] || fail "Use um terminal interativo para autorizar a instalação do motor."
read -r -p "Configurar APT, instalar Docker Engine, habilitar o serviço e ajustar o grupo docker? [s/N] " consent
[[ "$consent" == s || "$consent" == S ]] || fail "Instalação cancelada."

printf '%s\n' "O instalador usa o APT oficial do Docker e habilita o serviço no Debian." \
    "O usuário atual terá acesso ao socket Docker pelo grupo docker, com privilégios equivalentes a root."

sudo apt-get update
sudo apt-get install ca-certificates curl git python3 iproute2 coreutils util-linux

# Respeita um repositório oficial já configurado e evita registros duplicados.
docker_sources=/etc/apt/sources.list.d/docker.sources
if ! grep -qhsE '^[[:space:]]*(deb[[:space:]]|URIs:).*https://download\.docker\.com/linux/debian([[:space:]/]|$)' \
        /etc/apt/sources.list /etc/apt/sources.list.d/*.list /etc/apt/sources.list.d/*.sources >/dev/null; then
    [[ ! -e "$docker_sources" && ! -L "$docker_sources" ]] ||
        fail "Já existe uma configuração em $docker_sources. Confira-a antes de continuar."
    docker_key=$(mktemp)
    trap 'rm -f -- "$docker_key"' EXIT
    curl -fsSL --connect-timeout 15 --max-time 60 https://download.docker.com/linux/debian/gpg -o "$docker_key"
    sudo install -d -m 0755 /etc/apt/keyrings
    sudo install -m 0644 "$docker_key" /etc/apt/keyrings/docker-minicdn.asc
    sudo tee "$docker_sources" >/dev/null <<APT
Types: deb
URIs: https://download.docker.com/linux/debian
Suites: $VERSION_CODENAME
Components: stable
Architectures: $(dpkg --print-architecture)
Signed-By: /etc/apt/keyrings/docker-minicdn.asc
APT
    sudo apt-get update
fi

# Uma única transação permite ao APT resolver dependências antes de remover pacotes.
replace=()
for pkg in docker.io docker-compose docker-compose-v2 docker-doc docker-buildx podman-docker containerd runc; do
    if [[ $(dpkg-query -W -f='${db:Status-Status}' "$pkg" 2>/dev/null || true) == installed ]]; then
        replace+=("$pkg-")
    fi
done
sudo apt-get install docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin "${replace[@]}"

if (( ${#desktop_links[@]} )); then
    backup=$(sudo mktemp -d /var/backups/minicdn-docker-links.XXXXXX)
    for link in "${desktop_links[@]}"; do
        sudo cp -P --parents -- "$link" "$backup/"
        sudo unlink -- "$link"
    done
    printf 'Links antigos do Docker Desktop guardados em %s\n' "$backup"
fi

sudo systemctl enable --now docker.service
account=$(id -un)
if [[ " $(id -nG "$account") " != *" docker "* ]]; then
    sudo usermod -aG docker "$account"
fi

docker compose version
docker buildx version
docker compose -f - config --quiet <<'COMPOSE'
name: minicdn-docker-check
services:
  check:
    image: scratch
    networks:
      lab:
        gw_priority: 10
networks:
  lab: {}
COMPOSE
if docker version --format 'Docker Engine {{.Server.Version}}' 2>/dev/null; then
    printf '%s\n' "Docker pronto. Execute ./start.sh na raiz da Mini-CDN."
else
    sudo docker --host unix:///var/run/docker.sock version --format 'Docker Engine {{.Server.Version}}'
    printf '%s\n' "Abra uma nova sessão do Debian ou execute newgrp docker. Depois rode ./start.sh."
fi
