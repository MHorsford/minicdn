"""Escopo Docker fixo e canal para a API loopback do gerador."""
import http.client
import json
import os
from pathlib import Path
import re
import select
import subprocess
import threading
import time

ROOT = Path(__file__).resolve().parents[1]
DOCKER = ("docker", "--host", "unix:///var/run/docker.sock")
NETWORK = "minicdn-loadgen-044_lab"
INGRESS = "minicdn-controller-ingress"
SERVICES = ("origin", "edge1", "edge2", "catalog", "generator", "portal", "ingress")
PORTS = {"origin": 47080, "edge-01": 47181, "edge-02": 47182}
BINDINGS = {8090, 47080, 47089, 47181, 47182}


def http_get(port, path, *, method="GET", request_headers=None, limit=1024*1024, digest=None,
             cancel=lambda: None, timeout=2, first_byte=None):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    buf = bytearray()
    size = 0
    try:
        connection.request(method, path, headers=request_headers or {})
        response = connection.getresponse()
        block = response.read(1 if first_byte is not None else 16384)
        if block and first_byte is not None:
            first_byte()
        while block:
            cancel()
            size += len(block)
            if size > limit:
                raise ValueError("Resposta excedeu o orçamento de bytes.")
            if digest is not None:
                digest.update(block)
            else:
                buf.extend(block)
            block = response.read(16384)
        return response.status, dict((key.lower(), val) for key, val in response.getheaders()), bytes(buf), size
    finally:
        connection.close()


class Docker:
    def __init__(self, workspace, project, fixture, wan=None, portal_port=8090):
        if not re.fullmatch(r"minicdn-experiment-[a-f0-9]{10}", project):
            raise ValueError("Projeto Docker fora do perímetro.")
        self.workspace, self.project, self.wan = workspace, project, wan
        self.portal_port = portal_port
        self.env = {key: value for key, value in os.environ.items()
                    if not key.startswith(("DOCKER_", "COMPOSE_"))}
        self.env.update(DOCKER_HOST=DOCKER[-1], LOAD_FIXTURE=str(fixture or workspace), EXPERIMENT_ROOT=str(workspace), EXPERIMENT_PORTAL_PORT=str(portal_port))
        self.compose = (*DOCKER, "compose", "--env-file", "/dev/null", "-p", project,
                        "-f", "compose.loadgen.yml", "-f", "compose.controller.yml", "-f", "compose.experiment.yml")
        if wan:
            self.env.update(WAN_ORIGIN=wan, WAN_UID=str(os.getuid()), WAN_GID=str(os.getgid()))
            self.compose += ("-f", "compose.wan.yml")
        self.normal = (*self.compose, "-f", "compose.wan-normal.yml") if wan else self.compose
        self.metered = False
        self.ids = {}

    def run(self, *args, timeout=35, check=True):
        return subprocess.run(args, cwd=ROOT, env=self.env, text=True, capture_output=True,
                              timeout=timeout, check=check)

    def dc(self, *args, **kwargs):
        return self.run(*self.compose, *args, **kwargs)

    def initialize(self, build, active=False):
        if not active:
            self.run("bash", "scripts/loadgen-network.sh", timeout=55)
            self.run("bash", "scripts/controller-network.sh", timeout=55)
        self.run(*self.normal, "up", "-d", "--build" if build else "--no-build", timeout=290 if build else 120)

    def switch_wan(self, *, metered):
        if not self.wan:
            raise ValueError("Transição WAN fora do workspace autorizado.")
        # Recriação encerra workers/keepalive do caminho anterior e retira a rota externa dos Edges.
        self.run(*(self.compose if metered else self.normal), "up", "-d", "--no-deps", "--no-build",
                 "--force-recreate", "edge1", "edge2", timeout=90)
        self.metered = metered
        return self.verify()

    def verify(self):
        ids = self.dc("ps", "-q", timeout=20).stdout.split()
        bindings_expected = (BINDINGS-{8090})|{self.portal_port}
        if self.wan:
            bindings_expected.add(47081)
        services = set(SERVICES) if not self.wan else set(SERVICES)-{"origin", "catalog"}|{"wan"}
        if len(ids) != len(services):
            raise ValueError("Serviços incompletos no projeto do laboratório.")
        inspected = json.loads(self.run(*DOCKER, "inspect", *ids, timeout=20).stdout)
        normal_wan = self.wan and not self.metered
        outside_ips = {"ingress": "10.229.45.2"}
        if self.wan:
            outside_ips["wan"] = "10.229.45.3"
        if normal_wan:
            outside_ips.update(edge1="10.229.45.4", edge2="10.229.45.5")
        media_ips = {"edge1":"10.229.44.3", "edge2":"10.229.44.4", "generator":"10.229.44.6",
                     "portal":"10.229.44.7", "ingress":"10.229.44.8"}
        if self.wan:
            media_ips["wan"] = "10.229.44.2"
        found = {}
        for item in inspected:
            labels = item["Config"]["Labels"]
            name = labels["com.docker.compose.service"]
            if labels["com.docker.compose.project"] != self.project or name not in services:
                raise ValueError("Contêiner fora do projeto.")
            networks = set(item["NetworkSettings"]["Networks"])
            expected = {NETWORK, INGRESS} if name in outside_ips else {NETWORK}
            if networks != expected or name in outside_ips and (
                item["NetworkSettings"]["Networks"][INGRESS]["IPAddress"] != outside_ips[name]
            ):
                raise ValueError("Contêiner conectado a uma rede inesperada.")
            if name in media_ips and item["NetworkSettings"]["Networks"][NETWORK]["IPAddress"] != media_ips[name]:
                raise ValueError("IP interno fora da topologia autorizada.")
            bindings = [bind for values in item["NetworkSettings"]["Ports"].values() if values for bind in values]
            if name == "ingress":
                if len(bindings) != len(bindings_expected) or {int(bind["HostPort"]) for bind in bindings} != bindings_expected or any(
                    bind["HostIp"] != "127.0.0.1" for bind in bindings
                ):
                    raise ValueError("Portas de ingresso divergentes.")
            elif bindings:
                raise ValueError("Porta inesperada em serviço interno.")
            if name in ("edge1", "edge2"):
                expected_upstream = self.wan if normal_wan else "http://origin"
                env = item["Config"]["Env"]
                if "EDGE_UPSTREAM="+expected_upstream not in env or self.wan and (
                    f"EDGE_ISOLATED_RUN={int(self.metered)}" not in env
                ):
                    raise ValueError("Upstream fora do laboratório.")
                if normal_wan and "EDGE_QUICK_WAN=1" not in env:
                    raise ValueError("Saída contabilizada do gerador ausente no Edge.")
                conf = self.dc("exec", "-T", name, "nginx", "-T", timeout=15).stdout
                expected_probe = ("proxy_pass https://edge_origin_backend/healthz;" if normal_wan
                                  else 'set $probe_origin "http://origin";')
                if (f'set $edge_origin "{expected_upstream}";' not in conf or expected_probe not in conf or
                        normal_wan and ('map "1:$remote_addr" $quick_wan_request' not in conf or
                            any(line not in conf for line in ('"1:10.229.44.6" 1;', "server 10.229.44.2:80;",
                                                              "1 http://quick_wan_gateway;", "proxy_pass $media_upstream;")))):
                    raise ValueError("Upstream efetivo fora do perfil selecionado.")
            if name == "wan" and "WAN_ORIGIN="+self.wan not in item["Config"]["Env"]:
                raise ValueError("Saída WAN divergente.")
            host = item["HostConfig"]
            cores = host["NanoCpus"] / 1e9 or None
            found[name] = {"id": item["Id"], "cpu_quota_cores": cores, "memory_limit_bytes": host["Memory"] or None}
        networks = json.loads(self.run(*DOCKER, "network", "inspect", NETWORK, INGRESS).stdout)
        by_name = {net["Name"]: net for net in networks}
        if (not by_name[NETWORK]["Internal"] or by_name[INGRESS]["Internal"] or
            set(by_name[NETWORK]["Containers"]) != {entry["id"] for entry in found.values()} or
            set(by_name[INGRESS]["Containers"]) != {found[name]["id"] for name in outside_ips}):
            raise ValueError("Rede com endpoints ou política de isolamento divergentes.")
        self.ids = found
        return {"project": self.project, "services": found, "upstream": self.wan or "http://origin",
                "edge_path": "https-direct" if normal_wan else "metered" if self.wan else "fixture",
                "media_network": NETWORK, "ingress_network": INGRESS, "loopback_ports": sorted(bindings_expected)}

    def stop(self):
        self.dc("stop", "-t", "8", timeout=55)

    def stats(self):
        if not self.ids:
            return []
        by_id = {row["id"][:12]: (key, row) for key, row in self.ids.items()}
        raw = self.run(*DOCKER, "stats", "--no-stream", "--format", "{{json .}}", *by_id, timeout=9).stdout
        output = []
        for line in raw.splitlines():
            row = json.loads(line)
            name, limits = by_id[row["ID"][:12]]
            try:
                cpu = float(row["CPUPerc"].removesuffix("%"))
            except ValueError:
                cpu = None
            quota = limits["cpu_quota_cores"]
            output.append({"service": name, "cpu_percent": cpu,
                           "cpu_percent_of_quota": None if cpu is None or not quota else cpu / quota,
                           "memory_bytes": parse_bytes(row["MemUsage"].split("/")[0]),
                           "memory_limit_bytes": limits["memory_limit_bytes"], "cpu_quota_cores": quota})
        return output


def parse_bytes(text):
    match = re.fullmatch(r"\s*([\d.]+)\s*(B|KiB|MiB|GiB)\s*", text)
    return None if match is None else round(float(match[1]) * 1024**("B KiB MiB GiB".split().index(match[2])))


class Pipe:
    def __init__(self, docker):
        self.lock = threading.Lock()
        self.buffer = bytearray()
        self.child = subprocess.Popen([*docker.compose, "exec", "-T", "generator", "python", "-m", "loadgen.lab_bridge"],
                                      cwd=ROOT, env=docker.env, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        os.set_blocking(self.child.stdout.fileno(), False)

    def call(self, op, **params):
        data = json.dumps(dict(op=op, **params)).encode() + b"\n"
        with self.lock:
            self.child.stdin.write(data)
            self.child.stdin.flush()
            deadline = time.monotonic() + 10
            while b"\n" not in self.buffer:
                remaining = max(0, deadline-time.monotonic())
                if not select.select([self.child.stdout], [], [], remaining)[0]:
                    raise TimeoutError("Ponte do gerador sem resposta.")
                piece = os.read(self.child.stdout.fileno(), 65536)
                if not piece:
                    raise RuntimeError("Ponte do gerador encerrada.")
                self.buffer.extend(piece)
            line, _, rest = self.buffer.partition(b"\n")
            self.buffer = bytearray(rest)
        result = json.loads(line)
        if result["status"] >= 400:
            raise Rejected(result["status"], result.get("detail"))
        return result["result"]

    def close(self):
        self.child.stdin.close()
        try:
            self.child.wait(timeout=3)
        except subprocess.TimeoutExpired:
            self.child.terminate()
            self.child.wait(timeout=5)
        self.child.stdout.close()


class Rejected(RuntimeError):
    def __init__(self, status, detail):
        super().__init__(f"Gerador HTTP {status}: {detail}")
        self.status = status
