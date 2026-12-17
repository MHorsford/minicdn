"""Instalação e diagnóstico local do perfil integrado da MiniCDN."""

import argparse
from hashlib import sha256
import http.client
import ipaddress
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

from wan_gateway import origin_host

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = "https://origin.example.com"
DOCKER = ("docker", "--host", "unix:///var/run/docker.sock")
SOCKET = Path("/var/run/docker.sock")
PORTS = {47080, 47081, 47089, 47181, 47182}
NETWORKS = {
    "minicdn-loadgen-044_lab": ("10.229.44.0/28", True),
    "minicdn-controller-ingress": ("10.229.45.0/29", False),
}
COMPOSE_PROBE = """services:
  check:
    image: scratch
    networks:
      lab:
        gw_priority: 10
networks:
  lab: {}
"""


def run(*args, input=None):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("DOCKER_", "COMPOSE_"))}
    try:
        return subprocess.run(args, cwd=ROOT, env=env, input=input, text=True,
                              capture_output=True, timeout=60, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return subprocess.CompletedProcess(args, 1, "", "")


def docker(*args, input=None):
    return run(*DOCKER, *args, input=input)


def query(*args):
    result = docker(*args)
    if result.returncode:
        raise ValueError("Inventário Docker indisponível.")
    return result.stdout


def work_settings():
    root = Path(os.environ.get("MINICDN_WORKSPACE") or
                Path.home() / ".local/state/minicdn/platform-wan").resolve()
    port = int(os.environ.get("MINICDN_PORTAL_PORT") or 8090)
    if not 1024 <= port <= 65535 or port in PORTS:
        raise ValueError("A porta do portal é inválida ou já é reservada pela MiniCDN.")
    return root, port


def read_object(path):
    value = json.loads(path.read_text()) if path.is_file() else {}
    if not isinstance(value, dict):
        raise ValueError("Estado local inválido.")
    return value


def file_origin():
    path = ROOT / ".env.edges"
    if not path.exists():
        return ""
    values = [value.strip() for line in path.read_text(encoding="utf-8-sig").splitlines()
              for key, _, value in [line.partition("=")] if key.strip() == "EDGE_UPSTREAM"]
    if len(values) > 1:
        raise ValueError("Mantenha uma única entrada EDGE_UPSTREAM em .env.edges.")
    value = values[0] if values else ""
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        value = value[1:-1]
    return value


def validate_origin(value):
    if not value or value == EXAMPLE:
        raise ValueError("Informe o Origin HTTPS autorizado pela equipe.")
    return origin_host(value)


def configured_origin(state):
    value = os.environ.get("MINICDN_WAN_ORIGIN") or file_origin() or state.get("wan_origin", "")
    validate_origin(value)
    return value


def configure(origin):
    path = ROOT / ".env.edges"
    if path.exists() or path.is_symlink():
        if origin and origin != file_origin():
            raise ValueError(".env.edges existe e foi preservado. Edite a configuração local se quiser alterá-la.")
        print("[OK] .env.edges preservado.")
        return
    value = origin or os.environ.get("MINICDN_WAN_ORIGIN", "")
    validate_origin(value)
    template = (ROOT / ".env.edges.example").read_text()
    if template.count(f"EDGE_UPSTREAM={EXAMPLE}\n") != 1:
        raise ValueError("O arquivo de exemplo do Origin está inconsistente.")
    with tempfile.NamedTemporaryFile(mode="w", dir=ROOT, prefix=".env.edges.", delete=False) as handle:
        temporary = Path(handle.name)
        try:
            handle.write(template.replace(EXAMPLE, value, 1))
            handle.flush()
            try:
                os.link(temporary, path)
            except FileExistsError:
                raise ValueError(".env.edges foi criado em paralelo e ficou preservado.") from None
        finally:
            temporary.unlink(missing_ok=True)
    print("[OK] .env.edges criado com permissão privada.")


class Report:
    def __init__(self):
        self.errors = 0

    def error(self, message):
        self.errors += 1
        print("[ERRO]", message)

    @staticmethod
    def ok(message):
        print("[OK]", message)

    @staticmethod
    def warn(message):
        print("[AVISO]", message)


def version(value):
    return value if re.fullmatch(r"[A-Za-z0-9_.-]{1,32}", value) else "indisponível"


def local_tools(report):
    kernel = os.uname().release.casefold()
    system_file = Path("/etc/os-release")
    system = dict(line.split("=", 1) for line in system_file.read_text().splitlines()
                  if "=" in line) if system_file.is_file() else {}
    distro = version(system.get("ID", "").strip('"'))
    release = version(system.get("VERSION_ID", "").strip('"'))
    if "microsoft" in kernel and not ("microsoft-standard" in kernel or "wsl2" in kernel):
        report.error("WSL2 não identificado. No PowerShell, use wsl --list --verbose.")
    else:
        kind = "WSL2" if "microsoft" in kernel or "WSL_DISTRO_NAME" in os.environ else "Linux"
        report.ok(f"{kind} · {distro} {release} · {os.uname().machine}.")
    if sys.version_info < (3, 11):
        report.error("Use Python 3.11 ou superior no Linux.")
    else:
        report.ok(f"Python {version(sys.version.split()[0])}. Sem dependências pip no host.")
    missing = [tool for tool in ("bash", "flock", "realpath", "timeout", "nohup", "ss", "ip")
               if not shutil.which(tool)]
    if missing:
        report.error("Ferramentas ausentes: " + ", ".join(missing) + ". Use ./install.sh --install-deps no Debian/Ubuntu.")
    else:
        report.ok("Ferramentas Linux de operação disponíveis.")
    if not shutil.which("git"):
        report.warn("Git indisponível para atualizações.")
    if str(ROOT).startswith("/mnt/"):
        report.warn("Prefira o filesystem Linux, por exemplo ~/projects/minicdn.")
    for name in ("install.sh", "doctor.sh", "start.sh", "stop.sh", "scripts/platform.sh"):
        path = ROOT / name
        if not path.is_file() or b"\r\n" in path.read_bytes() or not os.access(path, os.X_OK):
            report.error(f"{name} precisa existir, ser executável e usar LF. Consulte o manual.")


def docker_check(report):
    if not shutil.which("docker"):
        report.error("Docker não encontrado. Abra o Docker Desktop e ative a integração WSL desta distribuição, ou consulte o modo nativo.")
        return False
    if os.environ.get("DOCKER_HOST") not in (None, "", DOCKER[-1]) or os.environ.get("DOCKER_CONTEXT") not in (None, "", "default"):
        report.warn("O Runner usa o socket local. O contexto configurado no terminal não determina o motor da MiniCDN.")
    engine = docker("version", "--format", "{{.Server.Version}}")
    if engine.returncode:
        if "permission denied" in engine.stderr.lower() or SOCKET.exists() and not os.access(SOCKET, os.W_OK):
            report.error("Permissão negada no socket Docker. Confira a integração Desktop ou o grupo docker no motor nativo e abra nova sessão.")
        elif not SOCKET.is_socket():
            report.error("Socket Docker ausente. Confira a integração Desktop ou o serviço docker no motor nativo.")
        else:
            report.error("Socket encontrado, mas o daemon não respondeu. Confira se o motor local está em execução.")
        return False
    report.ok("Docker Engine local " + version(engine.stdout.strip()) + ".")
    compose = docker("compose", "version", "--short")
    if compose.returncode:
        report.error("Docker Compose indisponível. Atualize o Desktop ou instale docker-compose-plugin no motor nativo.")
        return False
    if docker("compose", "-f", "-", "config", "--quiet", input=COMPOSE_PROBE).returncode:
        report.error("Compose incompatível com gw_priority. Use Compose 2.33.1 ou superior.")
        return False
    report.ok("Compose " + version(compose.stdout.strip()) + " aceita gw_priority.")
    if docker("buildx", "version").returncode:
        report.error("Docker Buildx indisponível. Atualize o Desktop ou instale docker-buildx-plugin no motor nativo.")
        return False
    return True


def inventory(report, state, port):
    ids = query("ps", "-q").split()
    containers = json.loads(query("inspect", *ids)) if ids else []
    ours, busy, owned_ports = set(), set(), set()
    wanted = PORTS | {port}
    for item in containers:
        labels = item["Config"]["Labels"] or {}
        project = labels.get("com.docker.compose.project")
        managed = project == state.get("project") and bool(state.get("project"))
        legacy = port == 8090 and project in {"minicdn-portal", "minicdn-edges"} and labels.get(
            "com.docker.compose.project.working_dir") == str(ROOT)
        ports = {int(bind["HostPort"]) for binds in (item["NetworkSettings"].get("Ports") or {}).values()
                 if binds for bind in binds}
        if managed:
            ours.add(item["Id"])
        if managed or legacy:
            owned_ports |= ports
        else:
            busy |= ports & wanted
    sockets = run("ss", "-H", "-ltn")
    for line in sockets.stdout.splitlines():
        fields = line.split()
        host, _, number = fields[3].rpartition(":") if len(fields) > 3 else ("", "", "")
        if host in {"*", "127.0.0.1", "0.0.0.0", "::", "[::]", "[::1]"} and number.isdecimal():
            busy |= {int(number)} & (wanted - owned_ports)
    if busy:
        report.error("Portas em uso: " + ", ".join(map(str, sorted(busy))) + ". Confira ss -ltn e docker ps.")
    elif not sockets.returncode:
        report.ok("Portas livres ou pertencentes à instalação selecionada.")
    else:
        report.warn("Não foi possível consultar os listeners do Linux.")
    network_ids = query("network", "ls", "-q").split()
    networks = json.loads(query("network", "inspect", *network_ids)) if network_ids else []
    conflicts = set()
    for name, (cidr, internal) in NETWORKS.items():
        subnet = ipaddress.ip_network(cidr)
        for obj in networks:
            ipam = obj["IPAM"].get("Config") or []
            ranges = [ipaddress.ip_network(row["Subnet"]) for row in ipam if row.get("Subnet")]
            if obj["Name"] != name:
                if any(other.version == 4 and subnet.overlaps(other) for other in ranges):
                    conflicts.add(cidr)
                continue
            labels = obj.get("Labels") or {}
            owner = (labels.get("org.minicdn.loadgen") == "local" or
                     labels.get("com.docker.compose.project") == "minicdn-loadgen-044") if internal else (
                         labels.get("org.minicdn.controller") == "loopback" and ipam and ipam[0].get("Gateway") == "10.229.45.1")
            if not (owner and ranges == [subnet] and obj["Driver"] == "bridge" and
                    obj["Internal"] == internal and set(obj.get("Containers") or {}) <= ours):
                conflicts.add(cidr)
    if conflicts:
        report.error("Bridge em uso, divergente ou sobreposta: " + ", ".join(sorted(conflicts)) +
                     ". Confira docker network ls e instalações concorrentes.")
    else:
        report.ok("Bridges reservadas compatíveis.")
    routes = run("ip", "-j", "-4", "route", "show")
    if not routes.returncode:
        for route in json.loads(routes.stdout):
            target = route.get("dst", "default")
            if target != "default" and not route.get("dev", "").startswith(("br-", "docker")):
                if any(ipaddress.ip_network(target, strict=False).overlaps(ipaddress.ip_network(cidr))
                       for cidr, _ in NETWORKS.values()):
                    report.warn("Rota do Linux ou VPN sobrepõe uma sub-rede reservada. Confira ip -4 route.")
                    break
    report.ok(f"Contêineres ativos no workspace: {len(ours)}.")
    if state.get("project"):
        volumes = query("volume", "ls", "-q", "--filter", "label=com.docker.compose.project=" + state["project"])
        report.ok(f"Volumes Docker do projeto: {len(volumes.split())}. O cache também usa diretórios no workspace.")


def doctor(remote):
    report = Report()
    local_tools(report)
    ready = docker_check(report)
    origin = ""
    try:
        work, port = work_settings()
        parent = next(item for item in (work, *work.parents) if item.is_dir())
        if not os.access(parent, os.W_OK | os.X_OK):
            report.error("Sem acesso para criar ou gravar o workspace.")
        free = shutil.disk_usage(parent).free / 1024**3
        report.ok(f"Espaço livre no filesystem do workspace: {free:.1f} GiB.")
        if free < 5:
            report.warn("Reserve espaço para imagens e cache. O disco do Docker Desktop pode ter limite próprio.")
        state = read_object(work / "workspace.json")
        if not state:
            if work.exists():
                report.error("Workspace já existe sem workspace.json. Use um caminho ainda inexistente.")
            else:
                report.ok("Workspace será criado na primeira execução.")
        elif not re.fullmatch(r"minicdn-experiment-[a-f0-9]{10}", state.get("project") or ""):
            report.error("O workspace selecionado não tem um projeto Docker compatível.")
        else:
            if state.get("portal_port") != port:
                report.error("A porta configurada difere da porta gravada no workspace.")
            if any(not (work / name).is_dir() for name in ("public", "inbox", "edge1/cache", "edge2/cache")):
                report.error("Faltam diretórios do workspace. Preserve os dados e consulte o manual.")
            try:
                status = read_object(work / "public/platform.json")
                online = status.get("online") and 0 <= time.time() - float(status["heartbeat"]) < 5
            except (ValueError, OSError, KeyError, TypeError):
                online = False
            (report.ok if online else report.warn)("Runner com heartbeat recente." if online else "Runner parado ou sem heartbeat recente.")
        try:
            origin = configured_origin(state)
            if state and origin != state.get("wan_origin"):
                report.error("Origin difere do gravado no workspace. Use a configuração anterior ou um novo workspace.")
            else:
                report.ok("Origin HTTPS configurado. Endereço omitido.")
        except (ValueError, OSError, TypeError):
            report.error("Origin ausente ou inválido. Confira .env.edges ou MINICDN_WAN_ORIGIN e rode ./install.sh.")
        if ready:
            inventory(report, state, port)
    except (ValueError, OSError, KeyError, TypeError, StopIteration):
        report.error("Não foi possível verificar o workspace, a porta ou o inventário local. Consulte o manual.")
    if remote:
        print("[INFO] Consulta remota explícita: GET /healthz por HTTPS, sem mídia.")
        if origin:
            connection = http.client.HTTPSConnection(validate_origin(origin), timeout=8)
            try:
                connection.request("GET", "/healthz")
                code = connection.getresponse().status
                if code == 200:
                    report.ok("Origin respondeu a /healthz.")
                else:
                    report.error(f"Origin respondeu HTTP {code} em /healthz.")
            except (OSError, http.client.HTTPException):
                report.error("Origin inacessível. Confira conectividade, DNS e certificado HTTPS.")
            finally:
                connection.close()
    else:
        print("[INFO] Sem consultas ao Origin. Para testar apenas /healthz use ./doctor.sh --origin.")
    return int(bool(report.errors))


def build_key():
    paths = [ROOT / ".dockerignore", ROOT / "media-manager/requirements.txt", *(ROOT.glob("compose.*.yml"))]
    paths.extend(path for base in ("portal", "generator") for path in (ROOT / base).rglob("*")
                 if path.is_file() and "__pycache__" not in path.parts and path.suffix not in {".pyc", ".pyo"}
                 and not path.name.endswith(":Zone.Identifier"))
    digest = sha256()
    for path in sorted(paths):
        digest.update(str(path.relative_to(ROOT)).encode() + b"\0" + sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="operation", required=True)
    sub.add_parser("read-origin")
    sub.add_parser("build-key")
    sub.add_parser("configure").add_argument("--origin")
    sub.add_parser("doctor").add_argument("--origin", action="store_true")
    args = parser.parse_args()
    try:
        if args.operation == "doctor":
            return doctor(args.origin)
        if args.operation == "configure":
            configure(args.origin)
        elif args.operation == "build-key":
            print(build_key())
        else:
            work, _ = work_settings()
            print(configured_origin(read_object(work / "workspace.json")))
        return 0
    except (ValueError, OSError, TypeError) as error:
        print("[ERRO]", error if type(error) is ValueError else "Configuração local inválida ou inacessível.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
