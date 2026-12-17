"""CLI local da emulação 05.1, executada pelo operador com acesso ao Docker."""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import ipaddress
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import time
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from portal.lab.netem_profile import IPS, Profile, read_profile

ROOT = Path(__file__).resolve().parents[2]
LAB = "minicdn-loadgen-044_lab"
INGRESS = "minicdn-controller-ingress"
IMAGE = "python:3.13.11-slim-trixie@sha256:2b9c9803c6a287cafa0a8c917211dddd23dcd2016f049690ee5219f5d3f1636e"
LABEL = "org.minicdn.netem"
# Conserva o limite de sobrevivência do auxiliar quando o Runner deixa de renovar.
RUNNER_HELPER_LEASE_S = 7500
RUNNER_HELPER_WATCH = """
from pathlib import Path
import sys
import time

lease = Path(sys.argv[1])
limit = int(sys.argv[2])
stamp = lease.stat().st_mtime_ns
deadline = time.monotonic() + limit
while time.monotonic() < deadline:
    time.sleep(min(10, limit))
    current = lease.stat().st_mtime_ns
    if current != stamp:
        stamp = current
        deadline = time.monotonic() + limit
"""
ROLES = {*IPS, "portal", "catalog"}
MATCH = re.compile(r"minicdn-netem\.[A-Za-z0-9]{8}")
HOST = "unix:///var/run/docker.sock"
ENV = {k: v for k, v in os.environ.items() if not k.startswith(("COMPOSE_", "DOCKER_"))
       and k not in {"LOAD_FIXTURE", "CONTROLLER_CONFIG_FILE"}}
ENV["DOCKER_HOST"] = HOST


def run(*args, seconds=14, env=ENV):
    result = subprocess.run(args, cwd=ROOT, text=True, capture_output=True, stdin=subprocess.DEVNULL,
                            timeout=seconds, env=env)
    if result.returncode != 0:
        raise RuntimeError(f"{args[0]} ({result.returncode}): {result.stderr.strip() or result.stdout.strip()}")
    return result.stdout.strip()


def docker(*args, seconds=14):
    return run("docker", *args, seconds=seconds)


def prepare_tools(path):
    path.mkdir()
    for name in ("ip", "tc", "ping", "ss"):
        binary = shutil.which(name)
        if binary is None:
            raise RuntimeError(f"Utilitário do Debian indisponível: {name}")
        shutil.copy(binary, path / name)
        for line in run("ldd", binary).splitlines():
            if "not found" in line:
                raise RuntimeError("Dependência compartilhada indisponível: " + line)
            lib = next((word for word in line.split() if word.startswith("/")), None)
            if lib:
                shutil.copy(lib, path / Path(lib).name)
    for parent in (Path("/usr/lib/x86_64-linux-gnu/tc"), Path("/usr/lib/tc")):
        for dist in parent.glob("*.dist"):
            shutil.copy(dist, path / dist.name)


@contextmanager
def lock(path, blocking=False):
    fd = os.open(path, os.O_NOFOLLOW | os.O_CREAT | os.O_RDWR, 0o600)
    with os.fdopen(fd, "r+") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX | (0 if blocking else fcntl.LOCK_NB))
        yield


def write(path, data):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    temp.replace(path)


def process_start(pid):
    try:
        return Path(f"/proc/{pid}/stat").read_text().rsplit(") ", 1)[1].split()[19]
    except (FileNotFoundError, PermissionError, IndexError):
        return None


def namespace(container):
    return docker("exec", container, "readlink", "/proc/self/ns/net")


class Lab:
    def __init__(self, work, *, project=None, wan=False, wan_direct=False):
        self.work = work.absolute()
        if (self.work.is_symlink() or not self.work.is_dir() or self.work.stat().st_uid != os.getuid()
                or self.work.stat().st_mode & 0o077):
            raise ValueError("Use um diretório privado para o controle de rede.")
        if project is None:
            if self.work.parent.resolve() != Path("/tmp") or not MATCH.fullmatch(work.name):
                raise ValueError("Use mktemp /tmp/minicdn-netem.XXXXXXXX.")
            project = self.work.name.replace(".", "-").lower()
        elif not re.fullmatch(r"minicdn-experiment-[a-f0-9]{10}", project) or self.work.name != "netem":
            raise ValueError("Projeto experimental fora do perímetro da emulação.")
        self.project, self.wan, self.wan_direct = project, wan, wan_direct
        self.integrated = self.work.name == "netem"
        self.suffix = "-" + uuid4().hex[:8] if self.integrated else ""
        self.caps = {"CAP_NET_ADMIN"} if self.integrated else {"CAP_NET_ADMIN", "CAP_NET_RAW"}
        self.state = self.work / "profile.json"
        self.inventory = self.work / "lab.json"
        self.helper_lease = self.work / "runner-lease"
        self.lease_attached = False

    def refresh_helper_lease(self):
        if self.lease_attached:
            os.utime(self.helper_lease, None)

    def log(self, event, **data):
        with (self.work / "events.jsonl").open("a") as file:
            file.write(json.dumps(dict(utc=datetime.now(timezone.utc).isoformat(),
                                       event=event, **data), ensure_ascii=False) + "\n")

    def compose(self, fixture, *args, seconds=14):
        return run("docker", "compose", "--env-file", "/dev/null", "-p", self.project,
                   "-f", "compose.loadgen.yml", "-f", "compose.controller.yml", *args,
                   env={**ENV, "LOAD_FIXTURE": fixture}, seconds=seconds)

    def owners(self):
        return json.loads(self.inventory.read_text())

    def services(self):
        ids = docker("ps", "-aq", "--filter", f"label=com.docker.compose.project={self.project}").split()
        if not ids:
            return {}
        services = {}
        for obj in json.loads(docker("inspect", *ids)):
            labels = obj["Config"]["Labels"]
            role = labels.get("com.docker.compose.service")
            if role not in ROLES or role in services or labels.get("com.docker.compose.project") != self.project:
                raise RuntimeError("Contêiner inesperado no projeto.")
            services[role] = obj["Id"]
        return services

    def helper(self, role):
        return f"{self.project}-{role}-tc{self.suffix}"

    def start(self, fixture):
        if self.inventory.exists() or self.services():
            raise RuntimeError("Use um workspace novo para iniciar outra geração.")
        if not (fixture / "public/videos").is_dir() or not (fixture / "catalog.json").is_file():
            raise ValueError("Selecione a fixture HLS sintética local da fase 04.")
        for check in ("loadgen-network.sh", "controller-network.sh"):
            run("bash", str(ROOT / "scripts" / check), seconds=54)
        prepare_tools(self.work / "tools")
        write(self.inventory, {"fixture": str(fixture), "project": self.project, "ids": {}, "helpers": {}})
        try:
            self.compose(str(fixture), "up", "-d", "--build", "--pull", "never", seconds=170)
            ids = self.services()
            if set(ids) != ROLES:
                raise RuntimeError("Serviços incompletos.")
            self.topology(ids)
            if any(docker("exec", ids[edge], "printenv", "EDGE_UPSTREAM") != "http://origin"
                   for edge in ("edge1", "edge2")):
                raise RuntimeError("Upstream fora do Origin local.")
            self.attach(ids, str(fixture))
        except BaseException:
            try:
                self.stop()
            except (RuntimeError, OSError, subprocess.SubprocessError) as error:
                self.log("start_cleanup_error", detail=str(error))
            raise

    def attach(self, ids, fixture):
        self.topology(ids)
        if not (self.work / "tools").is_dir():
            prepare_tools(self.work / "tools")
        helpers = {}
        mounts = ()
        command = ("sleep", "1800")
        if self.integrated:
            self.helper_lease.touch(mode=0o600)
            self.lease_attached = True
            mounts = ("--mount", f"type=bind,src={self.helper_lease},dst=/runner-lease,readonly")
            command = ("python", "-B", "-c", RUNNER_HELPER_WATCH, "/runner-lease", str(RUNNER_HELPER_LEASE_S))
        write(self.inventory, {"fixture": fixture, "project": self.project, "ids": ids, "helpers": helpers})
        for role in IPS:
            name = self.helper(role)
            helpers[role] = docker("run", "-d", "--init", "--name", name,
                                   "--label", f"{LABEL}={self.project}", "--label", f"{LABEL}.role={role}",
                                   "--network", "container:" + ids[role], "--pull", "never",
                                   "--cap-drop", "ALL", *(arg for cap in sorted(self.caps) for arg in ("--cap-add", cap)),
                                   "--read-only", "--security-opt", "no-new-privileges",
                                   "--memory", "48m", "--cpus", ".25", "--pids-limit", "20",
                                   "-e", "TC_LIB_DIR=/tools", "-v", f"{self.work}/tools:/tools:ro",
                                   "-v", f"{ROOT}/scripts/netem/measure.py:/measure.py:ro",
                                   *mounts, IMAGE, *command, seconds=45)
            write(self.inventory, {"fixture": fixture, "project": self.project,
                                   "ids": ids, "helpers": helpers})
        self.log("started", interfaces={role: self.identity(role) for role in IPS})

    def capabilities(self, *, attached=True):
        if not (self.work / "tools").is_dir():
            prepare_tools(self.work / "tools")
        # A sondagem usa um namespace descartável sem enlace com a mídia.
        script = """
set -eu
tc() { /tools/ld-linux-x86-64.so.2 --library-path /tools /tools/tc "$@"; }
tc -V
tc qdisc add dev lo root handle 510: prio bands 2 priomap 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0
tc qdisc add dev lo parent 510:2 handle 511: netem delay 1ms rate 5mbit limit 100
tc filter add dev lo parent 510: protocol ip pref 1 u32 match ip dst 127.0.0.1/32 flowid 510:2
if tc qdisc change dev lo parent 510:2 handle 511: netem loss random 1% seed 52 2>/dev/null; then
    echo seed-confirmed
fi
tc qdisc del dev lo root handle 510:
"""
        probe = f"{self.project}-netem-probe-{uuid4().hex[:8]}"
        try:
            result = docker("run", "--rm", "--name", probe, "--network", "none", "--pull", "never",
                            "--cap-drop", "ALL", "--cap-add", "NET_ADMIN", "--read-only",
                            "--security-opt", "no-new-privileges", "--memory", "48m", "--pids-limit", "12",
                            "-v", f"{self.work}/tools:/tools:ro", IMAGE, "sh", "-c", script, seconds=45)
        except BaseException:
            try:
                docker("stop", "-t", "1", probe)
            except (RuntimeError, OSError, subprocess.SubprocessError):
                pass
            raise
        baseline = self.verify()["profile"] is None if attached else not self.state.exists()
        return {"available": True, "seed_supported": "seed-confirmed" in result.splitlines(),
                "tc_version": result.splitlines()[0], "baseline_verified": baseline}


    def topology(self, ids):
        networks = json.loads(docker("network", "inspect", LAB, INGRESS))
        outside = {"ingress": "10.229.45.2"}
        if self.wan:
            outside["origin"] = "10.229.45.3"
        if self.wan_direct:
            outside.update(edge1="10.229.45.4", edge2="10.229.45.5")
        want = ((LAB, True, set(ids.values())), (INGRESS, False, {ids[role] for role in outside}))
        for obj, (name, inside, endpoints) in zip(networks, want):
            if (obj["Name"] != name or obj["Driver"] != "bridge" or obj["Internal"] != inside
                    or set(obj["Containers"]) != endpoints):
                raise RuntimeError("Topologia, rede interna ou conjunto de endpoints divergente.")
        if any(networks[1]["Containers"][ids[role]]["IPv4Address"] != address + "/29"
               for role, address in outside.items()):
            raise RuntimeError("Endereço de saída da topologia divergente.")
        addresses = {**IPS, "portal": "10.229.44.7"}
        if not self.wan:
            addresses["catalog"] = "10.229.44.5"
        for role, address in addresses.items():
            if networks[0]["Containers"][ids[role]]["IPv4Address"] != address + "/28":
                raise RuntimeError("Endereço da topologia divergente.")

    def helper_exec(self, helper, utility, *args):
        return docker("exec", helper, "/tools/ld-linux-x86-64.so.2", "--library-path", "/tools",
                      f"/tools/{utility}", *args)

    def identity(self, role, timings=None):
        started = time.monotonic()
        data = self.owners()
        target, helper = data["ids"][role], data["helpers"][role]
        endpoint, tool = json.loads(docker("inspect", target, helper))
        labels = tool["Config"]["Labels"]
        network = endpoint["NetworkSettings"]["Networks"].get(LAB, {})
        host = tool["HostConfig"]
        node_labels = endpoint["Config"]["Labels"]
        relay = self.wan and role == "origin"
        dual = role == "ingress" or relay or self.wan_direct and role in ("edge1", "edge2")
        if (node_labels.get("com.docker.compose.project") != self.project
                or node_labels.get("com.docker.compose.service") != ("wan" if relay else role)
                or network.get("IPAddress") != IPS[role] or network.get("IPPrefixLen") != 28
                or set(endpoint["NetworkSettings"]["Networks"]) != ({LAB, INGRESS} if dual else {LAB})
                or labels.get(LABEL) != self.project or labels.get(LABEL + ".role") != role
                or host["NetworkMode"] != "container:" + target or host["Privileged"]
                or set(host["CapAdd"]) != self.caps
                or set(host["CapDrop"]) != {"ALL"} or not endpoint["State"]["Running"]
                or not tool["State"]["Running"]):
            raise RuntimeError("Recusado: identidade do endpoint ou do auxiliar divergente.")
        inspected = time.monotonic()
        ns = namespace(helper)
        if ns != namespace(target):
            raise RuntimeError("Recusado: namespace mudou. Use stop para encerrar a geração do laboratório.")
        located = time.monotonic()
        links = json.loads(self.helper_exec(helper, "ip", "-j", "addr", "show"))
        matches = [row for row in links if row.get("address") == network["MacAddress"] and
                   any(a.get("local") == IPS[role] and a.get("prefixlen") == 28 for a in row["addr_info"])]
        if len(matches) != 1 or not re.fullmatch(r"eth[0-9]+", matches[0]["ifname"]):
            raise RuntimeError("Recusado: interface da bridge não identificada.")
        dev = matches[0]
        if timings is not None:
            timings[role] = {"inspect_s": inspected-started, "namespace_s": located-inspected,
                             "interface_s": time.monotonic()-located}
        return dict(helper=helper, namespace=ns, interface=dev["ifname"],
                    ifindex=dev["ifindex"], mac=dev["address"], address=IPS[role])

    def tc(self, dev, *args):
        return self.helper_exec(dev["helper"], "tc", *args)

    def qdiscs(self, dev):
        return json.loads(self.tc(dev, "-j", "-s", "qdisc", "show", "dev", dev["interface"]))

    def filters(self, dev):
        return json.loads(self.tc(dev, "-j", "-s", "filter", "show", "dev", dev["interface"], "parent", "510:"))

    def snapshot(self, devices):
        snapshot = {}
        for role, dev in devices.items():
            qdiscs = self.qdiscs(dev)
            snapshot[role] = {"identity": dev, "qdiscs": qdiscs,
                              "filters": self.filters(dev) if any(q["handle"] == "510:" for q in qdiscs) else []}
        return snapshot

    def apply(self, profile, owner):
        direct_origin = self.wan_direct and profile.values["link"] == "client-origin"
        if self.wan_direct and profile.values["link"] not in ("client-edge-01", "client-edge-02", "client-origin"):
            raise ValueError("A conexão HTTPS direta usa outra interface para chegar ao Origin.")
        if direct_origin:
            p = profile.values
            latency = p["rate_mbps"] is None and p["delay_ms"] > 0
            bandwidth = (p["rate_mbps"] is not None and 0.5 <= p["rate_mbps"] <= 20
                         and p["direction"] == "reverse" and p["delay_ms"] == 0)
            if p["loss_pct"] or p["jitter_ms"] or not (latency or bandwidth):
                raise ValueError("O Origin direto permite atraso ou banda de entrega (0,5 a 20 Mb/s).")
        if self.state.exists():
            raise RuntimeError("Já existe geração de perfil ativa. Faça reset ou aguarde seu término.")
        start = time.monotonic()
        self.topology(self.owners()["ids"])
        topology = time.monotonic()
        peers = profile.endpoints()
        if direct_origin:
            peers = {}
            if profile.values["direction"] in ("forward", "both"):
                peers["ingress"] = [IPS["origin"]]
                peers["generator"] = [IPS["origin"]]
            if profile.values["direction"] in ("reverse", "both"):
                # Uma fila de entrega compartilhada pelo player publico e gerador.
                peers["origin"] = [IPS["ingress"], IPS["generator"]]
        identities = {}
        devices = {role: self.identity(role, identities) for role in peers}
        identified = time.monotonic()
        for dev in devices.values():
            if not default(self.qdiscs(dev)):
                raise RuntimeError("Interface com qdisc preexistente. Nenhuma fila foi substituída.")
        checked = time.monotonic()
        state = dict(owner=owner, executor_pid=os.getpid(), executor_start=process_start(os.getpid()),
                     applied_epoch_s=None, profile=profile.values, devices=devices, peers=peers)
        write(self.state, state)
        self.log("requested", **state)
        try:
            installing = time.monotonic()
            if profile.shaped:
                for role, dev in devices.items():
                    add = ("qdisc", "add", "dev", dev["interface"])
                    self.tc(dev, *add, "root", "handle", "510:", "prio", "bands", "2", "priomap", *(["0"] * 16))
                    self.tc(dev, *add, "parent", "510:2", "handle", "511:", "netem", *profile.netem())
                    for pref, address in enumerate(peers[role], 1):
                        self.tc(dev, "filter", "add", "dev", dev["interface"], "parent", "510:",
                                "protocol", "ip", "pref", str(pref), "u32", "match", "ip", "dst",
                                address + "/32", "flowid", "510:2")
            installed = time.monotonic()
            status = self.verify(profile)
            status["timings"] = {"topology_s": topology-start, "identities": identities,
                                 "identity_total_s": identified-topology, "ownership_precheck_s": checked-identified,
                                 "journal_s": installing-checked, "installation_s": installed-installing,
                                 "kernel_confirmation_s": time.monotonic()-installed}
            state["applied_epoch_s"] = time.time()
            write(self.state, state)
            status["lease"] = lease(state)
            self.log("applied", status=status)
            return status
        except BaseException as error:
            self.log("apply_error", message=str(error))
            self.reset(owner)
            raise

    def change_rate(self, before, after, current_owner, owner):
        """Troca a taxa em uma geração existente, preservando os filtros."""
        unchanged = set(before.values) - {"rate_mbps", "duration_s", "offset_s"}
        if (not before.values["rate_mbps"] or not after.values["rate_mbps"]
                or before.endpoints() != after.endpoints()
                or any(before.values[key] != after.values[key] for key in unchanged)):
            raise ValueError("A troca em linha aceita somente uma alteração de taxa.")
        started = time.monotonic()
        self.topology(self.owners()["ids"])
        state = json.loads(self.state.read_text())
        if state["owner"] != current_owner or state["profile"] != before.values:
            raise RuntimeError("Propriedade da geração divergente.")
        previous = self.verify(before)
        verified = time.monotonic()
        # A restauração valida identidade e filtros. O journal de destino
        # registra inclusive uma mudança parcial caso o processo seja encerrado.
        state.update(owner=owner, profile=after.values, applied_epoch_s=None)
        write(self.state, state)
        try:
            for dev in state["devices"].values():
                self.tc(dev, "qdisc", "change", "dev", dev["interface"], "parent", "510:2",
                        "handle", "511:", "netem", *after.netem())
            installed = time.monotonic()
            status = self.verify(after)
            confirmed = time.monotonic()
            state["applied_epoch_s"] = time.time()
            write(self.state, state)
            status.update(previous=previous["interfaces"], lease=lease(state),
                          timings={"topology_ownership_and_verification_s": verified-started,
                                   "installation_s": installed-verified,
                                   "kernel_confirmation_s": confirmed-installed})
            self.log("rate_changed", status=status)
            return status
        except BaseException as error:
            self.log("change_rate_error", message=str(error))
            self.reset(owner)
            raise

    def tcp_retransmissions(self, roles):
        counts = {}
        for role in roles:
            dev = self.identity(role)
            lines = docker("exec", dev["helper"], "cat", "/proc/net/snmp").splitlines()
            tcp = [line.split() for line in lines if line.startswith("Tcp:")]
            if len(tcp) != 2 or "RetransSegs" not in tcp[0]:
                raise RuntimeError("Contador TCP RetransSegs indisponível.")
            counts[role] = int(tcp[1][tcp[0].index("RetransSegs")])
        return counts

    def verify(self, profile=None):
        if not self.state.exists():
            return self.status()
        current = json.loads(self.state.read_text())
        profile = profile or Profile(current["profile"])
        status = self.status()
        for role, row in status["interfaces"].items():
            if not profile.shaped:
                if not default(row["qdiscs"]):
                    raise RuntimeError("Baseline com qdisc inesperada.")
                continue
            by_handle = {q["handle"]: q for q in row["qdiscs"]}
            root, netem = by_handle.get("510:", {}), by_handle.get("511:", {})
            if (not owned_root(root) or netem.get("parent") != "510:2" or netem.get("kind") != "netem"
                    or not profile.verify_options(netem["options"])):
                raise RuntimeError(f"Filas ou parâmetros divergentes: {role}: {netem.get('options')}")
            matches = [f["options"]["match"] for f in row["filters"]
                       if f.get("options", {}).get("flowid") == "510:2"]
            expected = sorted(int(ipaddress.IPv4Address(ip)) for ip in current["peers"][role])
            actual = sorted(int(m["value"], 16) for m in matches
                            if m["mask"] == "ffffffff" and m["offmask"] == "" and m["off"] == 16)
            if actual != expected or len(matches) != len(expected):
                raise RuntimeError(f"Filtros divergentes: {role}")
        return status

    def status(self):
        current = json.loads(self.state.read_text()) if self.state.exists() else None
        devices = {role: self.identity(role) for role in (current["devices"] if current else IPS)}
        if current and devices != current["devices"]:
            raise RuntimeError("Identidade de interface mudou desde a aplicação.")
        snapshot = self.snapshot(devices)
        if not current and not all(default(row["qdiscs"]) for row in snapshot.values()):
            raise RuntimeError("Qdisc sem journal: intervenção manual necessária.")
        return {"profile": current["profile"] if current else None,
                "lease": lease(current) if current else None, "interfaces": snapshot}

    def reset(self, owner=None):
        if not self.state.exists():
            return {"restored": True, "changed": False}
        state = json.loads(self.state.read_text())
        if owner is not None and state["owner"] != owner:
            return {"restored": False, "changed": False}
        errors = {}
        previous = {}
        timings = {}
        for role, expected in state["devices"].items():
            try:
                dev = self.identity(role, timings)
                checked = time.monotonic()
                if dev != expected:
                    raise RuntimeError("Identidade da interface mudou.")
                before = self.qdiscs(dev)
                previous[role] = dict(qdiscs=before)
                if default(before):
                    continue
                root = next((q for q in before if q.get("root")), {})
                if not owned_root(root):
                    raise RuntimeError("A fila atual pertence a outra operação.")
                previous[role]["filters"] = self.filters(dev)
                if any(q["handle"] != "511:" or q["kind"] != "netem" or q.get("parent") != "510:2"
                       for q in before if not q.get("root")):
                    raise RuntimeError("Foi detectada fila filha não pertencente ao perfil.")
                expected_ips = {int(ipaddress.IPv4Address(ip)) for ip in state["peers"][role]}
                for flt in previous[role]["filters"]:
                    options = flt.get("options", {})
                    if options.get("match"):
                        match = options["match"]
                        if (options.get("flowid") != "510:2" or match["mask"] != "ffffffff"
                                or match["off"] != 16 or int(match["value"],16) not in expected_ips):
                            raise RuntimeError("Foi detectado filtro não pertencente ao perfil.")
                verified = time.monotonic()
                self.tc(dev, "qdisc", "del", "dev", dev["interface"], "root", "handle", "510:")
                removed = time.monotonic()
                if not default(self.qdiscs(dev)):
                    raise RuntimeError("Noqueue não restaurada.")
                timings[role].update(ownership_s=verified-checked, removal_s=removed-verified,
                                     kernel_confirmation_s=time.monotonic()-removed)
            except (RuntimeError, OSError, subprocess.SubprocessError) as error:
                errors[role] = str(error)
        if errors:
            self.log("reset_error", errors=errors, previous=previous)
            raise RuntimeError(f"Restauração incompleta, journal preservado: {errors}")
        self.state.unlink()
        self.log("restored", previous=previous)
        return {"restored": True, "changed": True, "previous": previous, "timings": timings}

    def stop(self):
        if not self.inventory.exists():
            return
        try:
            self.reset()
        except (RuntimeError, OSError, subprocess.SubprocessError) as error:
            self.log("stop_recovery", detail=str(error))
        errors = self.stop_helpers()
        # Os namespaces perdem suas qdiscs quando deixam de existir. Volumes ficam intactos.
        try:
            self.compose(self.owners()["fixture"], "stop", "-t", "6", seconds=45)
            left = docker("ps", "-q", "--filter", f"label=com.docker.compose.project={self.project}")
            if left or docker("ps", "-q", "--filter", f"label={LABEL}={self.project}"):
                raise RuntimeError("Laboratório ainda ativo.")
        except (RuntimeError, OSError, subprocess.SubprocessError) as error:
            errors["project"] = str(error)
        if errors:
            self.log("stop_error", errors=errors)
            raise RuntimeError(f"Parada incompleta: {errors}")
        self.log("stopped")


    def stop_helpers(self):
        errors = {}
        for role in reversed(IPS):
            try:
                ids = docker("ps", "-q", "--filter", f"label={LABEL}={self.project}",
                             "--filter", f"label={LABEL}.role={role}").split()
                if len(ids) > 1:
                    raise RuntimeError("Auxiliar duplicado, intervenção manual necessária.")
                if ids:
                    docker("stop", "-t", "2", ids[0], seconds=12)
            except (RuntimeError, OSError, subprocess.SubprocessError) as error:
                errors[role] = str(error)
        return errors


def lease(state):
    start = state.get("applied_epoch_s")
    return {"executor_alive": state.get("executor_start") is not None and
            process_start(state.get("executor_pid")) == state["executor_start"],
            "applied_epoch_s": start,
            "expected_end_epoch_s": None if start is None else start + state["profile"]["duration_s"]}


def owned_root(q):
    return q.get("kind") == "prio" and q.get("handle") == "510:" and q.get("root") and (
        q.get("options", {}).get("priomap") == [0] * 16 and q["options"].get("bands") == 2)


def default(qdiscs):
    return len(qdiscs) == 1 and qdiscs[0].get("kind") == "noqueue" and qdiscs[0].get("root")


def cancel(signum, _frame):
    raise InterruptedError(f"Sinal {signum}.")


def main():
    import uuid
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("start").add_argument("fixture", type=Path)
    actions.add_parser("apply").add_argument("profile", type=Path)
    for name in ("status", "verify", "reset", "stop"):
        actions.add_parser(name)
    args = parser.parse_args()
    lab = Lab(args.work)
    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, cancel)
    guard = lab.work / "lock"
    if args.action == "apply":
        profile = read_profile(args.profile)
        owner = uuid.uuid4().hex
        time.sleep(profile.values["offset_s"])
        try:
            with lock(guard):
                print(json.dumps(lab.apply(profile, owner), indent=2), flush=True)
            time.sleep(profile.values["duration_s"])
        finally:
            # Se um status já estiver em execução ao expirar, aguarda a leitura.
            with lock(guard, blocking=True):
                lab.reset(owner)
    else:
        with lock(guard):
            if args.action == "start":
                lab.start(args.fixture.resolve())
            elif args.action == "stop":
                lab.stop()
            else:
                result = getattr(lab, args.action)()
                lab.log(args.action, result=result)
                print(json.dumps(result, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, RuntimeError, OSError, KeyError, subprocess.SubprocessError) as error:
        sys.exit(str(error))
