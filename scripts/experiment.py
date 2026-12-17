#!/usr/bin/env python3
"""Experiment Runner e CLI. O acesso ao Docker existe apenas neste processo."""
import argparse
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import signal
import stat
import subprocess
import sys
import threading
import time
from urllib.request import Request, urlopen
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "portal"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "generator"))
from loadgen.hls import master, segments
from loadgen.report import render as render_report

from lab.contract import (
    BROWSER_START_MARGIN_S, ID, MAX_JSON, PLAYER_BUFFER_MARGIN_S, PLAYER_WARM_MIB, PLAYER_WARM_SECONDS, TERMINAL,
    WAN_WARM_LIMITS, command, heartbeat_fresh, read_json, scenario, send, supports_network, write_json,
)
from experiment_docker import Docker, PORTS, Pipe, Rejected, http_get
from experiment_records import MEDIA, attribution, corpus, offload, server_logs, utc
from experiment_network import NetworkRound
from experiment_quick import Quick
from experiment_w2 import Demand, Preparation, RETAINED_BYTES, retained_bytes
from netem.lab import Lab
from wan_gateway import INTERVAL, MARGIN, MAX_BODY, MIB, WAN_DEFAULT, WAN_MAX, origin_host, window_limits

ACTIVE = {"planned", "preparing", "warming", "running", "stopping"}
ERRORS = (OSError, RuntimeError, ValueError, TypeError, subprocess.SubprocessError)
SAMPLE_INTERVAL = 2.0
PREPARED_TTL_S = 2 * 60 * 60
PREPARED_PLAN_KEYS = ("media_id", "version", "edge", "play_seconds")


class Cancelled(RuntimeError):
    pass


def workspace(path, fixture, wan=None, portal_port=8090):
    if not 1024 <= portal_port <= 65535 or portal_port in (47080, 47081, 47089, 47181, 47182):
        raise ValueError("Porta do portal fora do perímetro.")
    root = Path(path).resolve()
    fixture = Path(fixture).resolve() if fixture else None
    if wan:
        origin_host(wan)
    elif not fixture or not (fixture / "catalog.json").is_file() or not (fixture / "public").is_dir():
        raise ValueError("A fixture local precisa conter catalog.json e public/.")
    root.mkdir(mode=0o711)
    project = "minicdn-experiment-" + uuid4().hex[:10]
    for directory in ("public/runs", "public/receipts", "inbox", "edge1/config/zones", "edge1/config/selection",
                      "edge1/cache", "edge2/config/zones", "edge2/config/selection", "edge2/cache"):
        (root / directory).mkdir(parents=True)
    (root / "inbox").chmod(0o1777)
    if wan:
        (root/"wan").mkdir(mode=0o700)
    write_json(root / "workspace.json", {"version": 1, "project": project,
                                         "fixture": str(fixture) if fixture else None, "wan_origin": wan,
                                         "portal_port": portal_port})
    return root


class Job:
    def __init__(self, root, raw):
        self.spec, budget = scenario(raw)
        self.id = uuid4().hex[:24]
        self.root = root / "public" / "runs" / self.id
        self.root.mkdir()
        self.cancel = threading.Event()
        self.collect_stop = threading.Event()
        self.lock = threading.RLock()
        self.events = []
        self.timeline = None
        self.browser_finished = threading.Event()
        self.browser_session = None
        self.w2 = None
        self.state = {"id": self.id, "state": "planned", "condition": self.spec["condition"],
                      "mode": self.spec["mode"], "environment": self.spec["environment"], "name": self.spec["load"]["name"],
                      "seed": self.spec["load"]["seed"], "browser_allowed": self.spec["browser"],
                      "budget": budget, "started_utc": utc(), "rounds": [], "active_engine": None,
                      "limitations": ["O cache do navegador fica fora do ensaio científico."]}
        write_json(self.root / "scenario.json", self.spec)
        self.update("planned")

    def update(self, state=None, **items):
        with self.lock:
            if state is not None:
                items["state"] = state
                self.events.append({"state": state, "utc": utc()})
                write_json(self.root / "events.json", self.events)
            self.state.update(items, updated_utc=utc())
            write_json(self.root / "state.json", self.state)

    def log(self, name, **data):
        with self.lock:
            self.events.append({"event": name, "utc": utc(), **data})
            write_json(self.root / "events.json", self.events)

    def check(self):
        if self.cancel.is_set():
            raise Cancelled("Cancelado pelo operador.")
        if self.timeline and self.timeline.error:
            raise RuntimeError(self.timeline.error)


class Runner:
    def __init__(self, root):
        self.root, self.public = root, root / "public"
        stored = read_json(root / "workspace.json")
        if not stored or stored.get("version") != 1:
            raise ValueError("Inicialize a área de trabalho pela CLI.")
        self.wan = stored.get("wan_origin")
        self.environment = "wan" if self.wan else "local"
        if self.wan:
            origin_host(self.wan)
        self.fixture = Path(stored["fixture"]) if stored.get("fixture") else None
        self.docker = Docker(root, stored["project"], self.fixture, self.wan, stored.get("portal_port", 8090))
        self.pipe = None
        self.job = self.worker = None
        self.stop_flag = threading.Event()
        self.inventory = None
        self.netem = None
        self.capabilities = {"available": False, "seed_supported": False}
        self.cache_state = {"edge-01": "hls", "edge-02": "hls"}
        self.receipts = self.public / "receipts"
        self.prepared_file = self.root / "prepared-player.json"
        self.w2_file = self.root / "w2-preparation.json"
        self.prepared_scope = sha256(str(self.wan or self.fixture).encode()).hexdigest()
        self.prepared = read_json(self.prepared_file, [])
        self.quick = Quick(self)

    def apply_cache(self, zone, *, reuse=False, prepare=False, extended=False):
        if reuse and (not re.fullmatch(r"lab_[a-f0-9]{24}_1", zone) or any(
            not path.is_dir() or path.is_symlink()
            for path in (self.root / edge / "cache" / zone for edge in ("edge1", "edge2"))
        )):
            raise ValueError("A zona do recorte não está disponível. Prepare novamente na janela autorizada.")
        for edge in ("edge1", "edge2"):
            control = self.root / edge / "config"
            config = control / "zones" / "run.conf"
            if zone not in ("off", "hls"):
                path = self.root / edge / "cache" / zone
                if not reuse:
                    path.mkdir(exist_ok=False)
                inactive = f"{PREPARED_TTL_S}s" if prepare or reuse else "20m"
                atomic_text(config, f"proxy_cache_path /var/cache/experiment/{zone} levels=1:2 keys_zone={zone}:4m "
                            f"max_size={128 if extended else 64}m inactive={inactive} use_temp_path=off;\n")
            else:
                config.unlink(missing_ok=True)
            selection = control / "selection" / "run.conf"
            if zone == "hls":
                selection.unlink(missing_ok=True)
            else:
                atomic_text(selection, f"~^/videos/ {zone};\n/_diag/cache {zone};\n")
            self.docker.dc("exec", "-T", edge, "nginx", "-t", timeout=15)
            self.docker.dc("exec", "-T", edge, "nginx", "-s", "reload", timeout=15)
        until = time.monotonic() + 12
        while time.monotonic() < until:
            found = {edge: http_get(PORTS[edge], "/_diag/cache", limit=128)[2].decode().strip()
                     for edge in ("edge-01", "edge-02")}
            if set(found.values()) == {zone}:
                self.cache_state = found
                return found
            time.sleep(.15)
        raise RuntimeError("Cache efetivo diverge da condição planejada.")

    def available_prepared(self):
        return [row for row in self.prepared if row["scope"] == self.prepared_scope and row["expires"] > time.time()]

    def set_prepared(self, rows):
        write_json(self.prepared_file, rows)
        self.prepared = rows

    def w2_recipe(self, spec):
        plan = {key: spec["browser_plan"][key] for key in PREPARED_PLAN_KEYS}
        recipe = read_json(self.w2_file, {})
        if recipe.get("scope") == self.prepared_scope and not recipe.get("ready") and recipe.get("plan") == plan:
            return recipe
        return None

    def remember_preparation(self, job):
        warm = read_json(job.root/"r1"/"warm.json", [])
        objects = [row for row in warm if row["phase"] == "warm"]
        if not objects or len(warm) != 2*len(objects):
            raise ValueError("A preparação ficou sem confirmação integral.")
        plan = job.spec["browser_plan"]
        now = time.time()
        row = {"id":job.id, "scope":self.prepared_scope, "expires":now+PREPARED_TTL_S,
               "plan":{k:plan[k] for k in PREPARED_PLAN_KEYS}, "objects":len(objects),
               "bytes":sum(row["bytes"] for row in objects), "margin":PLAYER_BUFFER_MARGIN_S}
        if job.spec.get("w2") == "prepare":
            recipe = self.w2_recipe(job.spec)
            row.update(w2=True, zone=recipe["zone"])
        available = [old for old in self.available_prepared() if old["plan"] != row["plan"]]
        self.set_prepared([row, *available[:7]])
        job.update(prepared_id=job.id, prepared_expires=row["expires"])
        if row.get("w2"):
            recipe["ready"] = True
            write_json(self.w2_file, recipe)

    def require_prepared(self, spec):
        entry = next((row for row in self.available_prepared() if row["id"] == spec["prepared_id"]), None)
        if not entry or bool(entry.get("w2")) != bool(spec.get("w2")) or entry["margin"] != PLAYER_BUFFER_MARGIN_S or any(
            spec["browser_plan"][key] != entry["plan"][key] for key in PREPARED_PLAN_KEYS
        ):
            raise ValueError("Recorte incompatível ou vencido. Prepare a publicação e o Edge selecionados.")
        return entry

    def player_cache_headers(self):
        # O Nginx considera Vary: Origin ao escolher uma entrada de cache.
        accept = "run-experimental" if self.wan else "browser-experimental"
        return {"Origin": f"http://127.0.0.1:{self.docker.portal_port}",
                "Accept": f"application/vnd.minicdn.{accept}",
                "Cache-Control": "no-cache", "Pragma": "no-cache"}

    def reuse_player(self, job, part, entry):
        source = self.public/"runs"/entry["id"]
        status = read_json(source/"state.json", {})
        observations = [row for row in read_json(source/"r1"/"warm.json", []) if row["phase"] == "warm"]
        plan = entry["plan"]
        root = f'/videos/{plan["media_id"]}/{plan["version"]}/'
        if (status.get("state") != "completed" or status.get("prepared_id") != entry["id"] or
            len(observations) != entry["objects"] or not observations or
            sum(row["bytes"] for row in observations) != entry["bytes"] or entry["bytes"] > (retained_bytes(entry["plan"]) if entry.get("w2") else PLAYER_WARM_MIB*MIB) or
            any(not MEDIA.fullmatch(row["path"]) or not row["path"].startswith(root) or row["edge"] != plan["edge"]
                or not 0 < row["bytes"] <= MAX_BODY or not re.fullmatch(r"[a-f0-9]{64}", row["sha256"])
                for row in observations)):
            raise ValueError("Registro do cache incompleto. Prepare o recorte novamente.")
        verified = []
        browser_headers = self.player_cache_headers()
        bytes_read = 0
        started = time.monotonic()
        verify_seconds = (90 if entry["plan"]["play_seconds"] == 120 else 60) if entry.get("w2") else 20
        for row in observations:
            job.check()
            if not entry.get("w2") or len(verified) % 8 == 0:
                job.update(preparation={"stage":"revalidate", "planned":len(observations), "prepared":0,
                                        "verified":len(verified), "bytes":bytes_read})
            left = verify_seconds - (time.monotonic()-started)
            if left <= 0:
                raise TimeoutError(f"A verificação local excedeu {verify_seconds} s. Tente novamente.")
            digest = sha256()
            try:
                code, headers, _, size = http_get(PORTS[plan["edge"]], row["path"], request_headers=browser_headers,
                                                  limit=row["bytes"], digest=digest, timeout=min(3,left), cancel=job.check)
            except ValueError:
                code, headers, size = None, {}, None
            if code != 200 or headers.get("x-cache-status") != "HIT" or size != row["bytes"] or digest.hexdigest() != row["sha256"]:
                self.set_prepared([item for item in self.prepared if item["id"] != entry["id"]])
                raise RuntimeError("Objeto ausente ou alterado no cache. Prepare o recorte novamente.")
            verified.append({**row, "phase":"reuse-verify", "cache":"HIT",
                             "request_id":headers.get("x-request-id")})
            bytes_read += size
        write_json(part/"warm.json", verified)
        job.update(preparation={"stage":"reused", "planned":len(observations), "prepared":0,
                                "verified":len(verified), "bytes":entry["bytes"]})
        job.log("prepared_revalidated", prepared_id=entry["id"], hits=len(verified),
                seconds=time.monotonic()-started)

    def reset_connection_pools(self, check):
        """Retira workers antigos após warm-up, preservando as zonas e os arquivos."""
        def workers(edge):
            output = self.docker.dc("exec", "-T", edge, "ps", "-o", "pid,args", timeout=12).stdout
            return {int(line.split()[0]) for line in output.splitlines() if "nginx: worker process" in line}

        previous = {edge: workers(edge) for edge in ("edge1", "edge2")}
        if any(not group for group in previous.values()):
            raise RuntimeError("Não foi possível observar os workers antes da troca.")
        for edge in previous:
            check()
            self.docker.dc("exec", "-T", edge, "nginx", "-s", "reload", timeout=12)
        deadline = time.monotonic()+12
        while time.monotonic() < deadline:
            check()
            current = {edge: workers(edge) for edge in previous}
            if all(len(current[edge]) == len(old) and not current[edge] & old for edge, old in previous.items()):
                return {"method": "worker-reload", "old": {k: sorted(v) for k,v in previous.items()},
                        "current": {k: sorted(v) for k,v in current.items()}, "observed_utc": utc()}
            time.sleep(.15)
        raise RuntimeError("Ainda há workers antigos no pool do ensaio.")

    def wan_status(self):
        if not self.wan:
            return None
        folder = self.root/"wan"
        lease = read_json(folder/"lease.json", {})
        used = read_json(folder/"meter.json", {})
        if used.get("id") != lease.get("id"):
            used = {}
        deadline = lease.get("deadline", 0)
        started = lease.get("opened", 0)
        limits = lease.get("limits", WAN_DEFAULT)
        state = {"open": started <= time.time() < deadline and used.get("failures", 0) < 2,
                 "deadline": deadline, "seconds_left": max(0, deadline-time.time()), "attempts": used.get("attempts", 0), "bytes": used.get("bytes", 0),
                 "attempt_limit": limits["attempts"], "byte_limit": limits["mib"]*MIB, "window_seconds": limits["seconds"], "interval_s": INTERVAL, "margin_bytes": MARGIN,
                 "default_limits": WAN_DEFAULT, "max_limits": WAN_MAX,
                 "sealed": (folder / "sealed.json").is_file(), "warm_client_limits": WAN_WARM_LIMITS}
        state["open"] = state["open"] and state["attempts"] < state["attempt_limit"] and state["bytes"] < state["byte_limit"]
        return state

    def wan_open(self, requested=None):
        if not self.wan or self.quick.engine or self.worker and self.worker.is_alive():
            raise ValueError("Abra a janela WAN com o executor ocioso no perfil WAN.")
        self.inventory = self.docker.verify()
        file = self.root/"wan"/"lease.json"
        prior = read_json(file, {})
        now = time.time()
        if now < prior.get("deadline", 0):
            raise ValueError("A janela anterior ainda não expirou. O orçamento não foi renovado.")
        limits = window_limits(requested if requested is not None else WAN_DEFAULT)
        write_json(file, {"id": uuid4().hex, "opened": now, "deadline": now+limits["seconds"], "limits": limits})
        return self.wan_status()

    def warm_wan_catalogue(self, job):
        cursor = None
        for _ in range(12):
            job.check()
            target = "/api/v1/catalog?limit=20"
            if cursor:
                target += "&after=" + cursor
            status, _, body, _ = http_get(47089, target, limit=64*1024, timeout=12)
            if status != 200:
                raise RuntimeError(f"Catálogo do experimento WAN retornou HTTP {status}.")
            next_cursor = json.loads(body).get("next_after")
            if next_cursor is None:
                return
            if not re.fullmatch(r"[a-f0-9]{32}", next_cursor) or cursor and next_cursor <= cursor:
                raise ValueError("Cursor inválido no catálogo WAN do experimento.")
            cursor = next_cursor
        raise ValueError("Catálogo experimental excedeu o limite de paginação.")

    def remote_corpus(self, trace, job):
        models = {}
        for entry in trace:
            for obj in entry["objects"]:
                path = obj["path"]
                if path in models:
                    continue
                job.check()
                if not MEDIA.fullmatch(path):
                    raise ValueError("Objeto fora do corpus WAN.")
                digest = sha256()
                status, _, _, size = http_get(PORTS["origin"], path, limit=MAX_BODY, digest=digest,
                                              timeout=12, cancel=job.check)
                observed = digest.hexdigest()
                if status != 200 or not size or obj.get("expected_sha") not in (None, observed):
                    raise RuntimeError("Corpus WAN indisponível ou divergente.")
                models[path] = {"sha256": observed, "bytes": size}
        return models

    def block_direct_origin(self):
        if not self.wan:
            return
        folder = self.root / "wan"
        (folder / "direct-origin.enabled").unlink(missing_ok=True)
        deadline = time.monotonic() + 20
        with (folder / "direct-origin.lock").open("a+b") as lock:
            while True:
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    return
                except BlockingIOError:
                    if time.monotonic() >= deadline:
                        raise RuntimeError("O retransmissor direto ainda possui conexoes.")
                    time.sleep(.1)

    def status(self, online=True):
        if online and self.netem:
            self.netem.refresh_helper_lease()
        active = None if self.worker is None or not self.worker.is_alive() else self.job.state
        if self.wan:
            marker = self.root / "wan" / "direct-origin.enabled"
            if (online and not self.stop_flag.is_set() and not active and not self.docker.metered
                    and self.wan == "https://origin.example.invalid"
                    and (self.inventory or {}).get("edge_path") == "https-direct"):
                marker.touch(mode=0o600, exist_ok=True)
            else:
                marker.unlink(missing_ok=True)
        epoch = active.get("demand_epoch") if active else None
        remaining = max(0, self.job.spec["load"]["global_limits"]["duration_s"] -
                        (time.monotonic()-epoch["monotonic_s"])) if epoch else None
        recipe = read_json(self.w2_file, {}) if self.wan else {}
        lease = read_json(self.root/"wan/lease.json", {}) if self.wan else {}
        batch = {key: recipe.get(key) for key in ("plan","planned","present","bytes","ready")}
        batch["windows"] = len(recipe.get("windows", []))
        batch["new_window"] = not any(row["lease"] == lease.get("id") for row in recipe.get("windows", []))
        write_json(self.public / "platform.json",
                   {"online": online, "heartbeat": time.time(), "updated_utc": utc(),
                    "environment": self.environment, "project": self.docker.project, "upstream": self.wan or "http://origin",
                    "wan": self.wan_status(), "wan_experiment": self.docker.metered,
                    "prepared": [{**{k:row[k] for k in ("id","expires","plan","objects","bytes")},
                                   "w2":row.get("w2", False)} for row in self.available_prepared()],
                    "w2_preparation": batch if recipe else None,
                    "cache_modes": self.cache_state, "inventory": self.inventory, "netem": self.capabilities,
                    "quick": self.quick.snapshot(),
                    "active": None if not active else {"id": active["id"], "state": active["state"],
                                                        "mode": active["mode"], "condition": active["condition"],
                                                        "browser_allowed": active["browser_allowed"], "w2":self.job.spec.get("w2"),
                                                        "browser_plan": self.job.spec.get("browser_plan"), "prepared_id": self.job.spec.get("prepared_id"),
                                                        "demand_epoch": epoch, "demand_remaining_s": remaining,
                                                        "browser_start_margin_s": BROWSER_START_MARGIN_S,
                                                        "browser_reserved": self.job.browser_session is not None}})

    def preflight(self, job):
        if self.wan and not self.docker.metered:
            raise RuntimeError("A carga WAN exige Edges isolados com saída contabilizada.")
        self.inventory = self.docker.verify()
        if self.netem and self.capabilities["available"]:
            if self.netem.verify()["profile"] is not None:
                raise RuntimeError("Recuperação obrigatória antes de preparar a rodada.")
            job.log("network_preflight_verified", treatment="baseline")
        if self.pipe.call("health").get("status") != "ok":
            raise RuntimeError("Gerador local indisponível.")
        probes = []
        edge_probe = "/healthz" if self.wan else "/_diag/media"
        for port, path in ((self.docker.portal_port, "/healthz"), (47080, "/healthz"), (47181, edge_probe), (47182, edge_probe)):
            job.check()
            t0 = time.monotonic()
            status, headers, _, size = http_get(port, path, limit=256)
            probes.append({"port": port, "path": path, "status": status, "bytes": size,
                           "request_id": headers.get("x-request-id"), "utc": utc(),
                           "http_elapsed_ms": (time.monotonic()-t0)*1000})
            job.log("preflight_probe", probe=probes[-1])
            if status != 200:
                raise RuntimeError("Falha de saúde antes da carga.")
        if job.spec["mode"] == "scientific":
            dashboard = self.controller_dashboard()
            if any(sum(edge["sessions"].values()) for edge in dashboard["edges"]):
                raise RuntimeError("Encerre as sessões abertas antes da rodada científica.")

    def controller_dashboard(self):
        req = Request(f"http://127.0.0.1:{self.docker.portal_port}/api/edges",
                      headers={"X-MiniCDN-Control": "1", "Host": "127.0.0.1:8090"})
        with urlopen(req, timeout=4) as response:
            return json.load(response)

    def sampling(self, job):
        samples, controller = [], {}
        while not job.collect_stop.is_set():
            started = time.monotonic()
            try:
                sample = {"utc": utc(), "services": self.docker.stats()}
            except ERRORS as error:
                sample = {"utc": utc(), "error": type(error).__name__, "services": None}
            samples.append(sample)
            write_json(job.root / "resources.json", {"method": "docker stats --no-stream",
                       "requested_interval_s": SAMPLE_INTERVAL, "samples": samples})
            timeline = job.timeline
            if timeline and timeline.epoch and job.state["state"] == "running":
                try:
                    view = self.controller_dashboard()
                    row = {"utc": utc(), "offset_s": time.monotonic()-timeline.epoch["monotonic_s"],
                           "edges": view["edges"], "decisions": view["decisions"]}
                except ERRORS as error:
                    row = {"utc": utc(), "error": note(error), "edges": None}
                rows = controller.setdefault(timeline.file.parent, [])
                rows.append(row)
                write_json(timeline.file.parent / "controller.json", rows)
            job.collect_stop.wait(max(.1, SAMPLE_INTERVAL-(time.monotonic()-started)))

    def collect_engine(self, engine_id, path):
        self.docker.dc("cp", f"generator:/results/{engine_id}/.", str(path), timeout=30)

    def run_engine(self, job, engine_id, raw, store, *, plan=False, frozen=None):
        job.update(active_engine=engine_id)
        self.pipe.call("start", payload={"run_id": engine_id, "scenario": raw, "trace": frozen, "plan_only": plan})
        deadline = time.monotonic()+raw["global_limits"]["duration_s"]+10
        try:
            while time.monotonic() < deadline:
                job.check()
                report = self.pipe.call("status", id=engine_id)
                if not plan:
                    job.update(live=report)
                if report.get("finalized"):
                    if report["status"] != "completed":
                        raise RuntimeError(report.get("reason") or "Gerador interrompido.")
                    return report
                total = sum(row["attempts"] for row in report["delivery"].values())
                failed = sum(row["errors"] for row in report["delivery"].values())
                if total >= 5 and failed * 2 > total:
                    raise RuntimeError("Interrompido após maioria das tentativas falhar.")
                job.cancel.wait(.25)
            raise TimeoutError("Prazo do gerador excedido.")
        finally:
            # DELETE espera o fechamento das tarefas e conexões no gerador.
            self.pipe.call("cancel", id=engine_id)
            self.collect_engine(engine_id, store)
            job.update(active_engine=None)

    def warm(self, job, directory, trace, models):
        groups = {group["id"]: group["destination"] for group in job.spec["load"]["groups"]}
        expected = ([(edge, path) for edge in ("edge-01", "edge-02") for path in sorted(models)]
                    if job.spec["condition"] == "R" else
                    sorted({(groups[row["group_id"]], obj["path"]) for row in trace for obj in row["objects"]}))
        for edge in ("edge-01", "edge-02"):
            if sum(models[path]["bytes"] for dest, path in expected if dest == edge) > 32 * 1024**2:
                raise ValueError("Aquecimento ultrapassa 32 MiB únicos no Edge.")
        deadline = time.monotonic()+45
        observations = []
        prepared = verified = received = 0
        job.update(preparation={"stage":"segments","planned":len(expected),"prepared":0,"verified":0,"bytes":0})
        for method in ("GET", "HEAD"):
            for edge, path in expected:
                job.check()
                if time.monotonic() > deadline:
                    raise TimeoutError("Aquecimento excedeu 45 s.")
                checksum = sha256()
                status, headers, _, size = http_get(PORTS[edge], path, method=method,
                    limit=models[path]["bytes"], digest=checksum, cancel=job.check, timeout=12 if self.wan else 2)
                cache = headers.get("x-cache-status")
                observations.append({"phase": "warm" if method == "GET" else "warm-verify", "utc": utc(),
                                     "edge": edge, "path": path, "status": status, "cache": cache, "bytes": size,
                                     "request_id": headers.get("x-request-id")})
                write_json(directory / "warm.json", observations)
                if (status != 200 or (method == "GET" and (cache != "MISS" or checksum.hexdigest() != models[path]["sha256"]))
                        or (method == "HEAD" and cache != "HIT")):
                    raise RuntimeError("A cobertura do aquecimento diverge do plano.")
                prepared += method == "GET"
                verified += method == "HEAD"
                received += size
                job.update(preparation={"stage":"segments" if method == "GET" else "verify",
                           "planned":len(expected),"prepared":prepared,"verified":verified,"bytes":received,
                           "latest":path.rsplit("/",1)[-1]})
                job.cancel.wait(.06)

    def prepare_player(self, job, directory):
        plan = job.spec["browser_plan"]
        root = f'/videos/{plan["media_id"]}/{plan["version"]}/'
        port = PORTS[plan["edge"]]
        browser_headers = self.player_cache_headers()
        observations = []
        remaining = PLAYER_WARM_MIB*MIB
        end = time.monotonic() + PLAYER_WARM_SECONDS
        transfer_paths = None
        prepared = verified = 0

        def progress(stage, path=None):
            job.update(preparation={"stage": stage, "planned": transfer_paths,
                        "prepared": prepared, "verified": verified,
                        "bytes": PLAYER_WARM_MIB*MIB-remaining,
                        "latest": path.removeprefix(root) if path else None})

        def timeout(limit):
            job.check()
            left = end - time.monotonic()
            if left <= 0:
                raise RuntimeError("O prazo de aquecimento terminou. Encurte o recorte ou selecione uma mídia com menos segmentos.")
            return min(limit, left)

        def get(path, playlist=False):
            nonlocal remaining, prepared
            if remaining <= 0:
                raise RuntimeError("A preparação atingiu o teto de 32 MiB. Encurte o recorte ou use uma mídia menor.")
            digest = sha256()
            try:
                code, headers, body, size = http_get(port, path, request_headers=browser_headers,
                    limit=min(remaining, 64*1024 if playlist else MAX_BODY), digest=None if playlist else digest,
                    timeout=timeout(12), cancel=job.check)
            except ValueError as error:
                raise RuntimeError("Um objeto excedeu a cota disponível para o aquecimento. Encurte o recorte ou use uma mídia menor.") from error
            if code == 429:
                raise RuntimeError("A janela WAN não admitiu o próximo objeto. Confira o saldo e o prazo ou encurte o recorte.")
            if code != 200 or headers.get("x-cache-status") != "MISS" or not size:
                raise RuntimeError(f"Falha ao preparar {path.removeprefix(root)}: HTTP {code}, cache {headers.get('x-cache-status')}.")
            remaining -= size
            prepared += 1
            observations.append({"path": path, "bytes": size, "sha256": sha256(body).hexdigest() if playlist else digest.hexdigest(),
                                 "cache": "MISS", "phase": "warm", "edge": plan["edge"],
                                 "request_id": headers.get("x-request-id")})
            write_json(directory/"warm.json", observations)
            progress("segments" if transfer_paths is not None else "playlists", path)
            return body

        progress("playlists")
        variants = master(get(root+"master.m3u8", playlist=True))
        if plan["quality"] != "auto" and plan["quality"] not in variants:
            raise ValueError("Representação fixa ausente do manifesto.")
        queued = []
        for variant in variants.values():
            prefix = root+variant.rsplit("/",1)[0]+"/"
            position = 0
            for filename, duration in segments(get(root+variant, playlist=True)):
                if position >= plan["play_seconds"]+PLAYER_BUFFER_MARGIN_S:
                    break
                queued.append(prefix+filename)
                position += duration
            if position < plan["play_seconds"]:
                raise ValueError("A mídia não cobre o recorte indicado.")
        transfer_paths = prepared + len(queued)
        progress("segments")
        if self.wan:
            window = self.wan_status()
            if (window["attempts"] + len(queued) > window["attempt_limit"] or
                    window["byte_limit"] - window["bytes"] <= len(queued)*MARGIN):
                raise RuntimeError(f"As playlists confirmaram {transfer_paths} objetos. O saldo WAN não cobre a preparação. Encurte o recorte.")
            if len(queued)*INTERVAL >= min(end-time.monotonic(), window["deadline"]-time.time()):
                raise RuntimeError(f"As playlists confirmaram {transfer_paths} objetos. O espaçamento WAN não cabe no prazo. Encurte o recorte.")
        for path in queued:
            get(path)

        if self.wan:
            self.seal_wan(job, directory)
        for row in observations.copy():
            code, headers, _, _ = http_get(port, row["path"], method="HEAD", request_headers=browser_headers,
                limit=0, timeout=timeout(3), cancel=job.check)
            if code != 200 or headers.get("x-cache-status") != "HIT":
                raise RuntimeError("O Edge não confirmou HIT no objeto preparado.")
            verified += 1
            observations.append({**row, "phase": "warm-verify", "cache": "HIT", "bytes": 0,
                                 "request_id": headers.get("x-request-id")})
            progress("verify", row["path"])
        write_json(directory/"warm.json", observations)
        progress("verified")

    def seal_wan(self, job, part):
        write_json(self.root/"wan/sealed.json", {"run_id": job.id, "utc": utc()})
        code, _, body, _ = http_get(PORTS["origin"], "/_diag/sealed", limit=64, timeout=12, cancel=job.check)
        if code != 200 or body != b"sealed\n":
            raise RuntimeError("O gateway não confirmou o bloqueio da saída WAN.")
        write_json(part/"wan-demand-start.json", self.wan_status())
        job.log("wan_sealed", detail="Demanda limitada aos HITs locais.")

    def demonstrate_object(self, job, part):
        condition = job.spec["condition"]
        sample = job.spec["object_demo"]
        prefix = "" if sample["profile"] == "fixed" else sample["profile"]+"/"
        uri = f'/videos/{sample["media_id"]}/{sample["version"]}/{prefix}segment00000.ts'
        destination = "origin" if condition == "A" else sample["edge"]
        start_utc, started = utc(), time.monotonic()
        rows = []
        burned = 0

        def fetch(expected, phase):
            nonlocal burned
            job.check()
            first = None
            digest = sha256()
            began = time.monotonic()

            def mark():
                nonlocal first
                first = time.monotonic()

            limit = min(MAX_BODY, job.state["budget"]["bytes"] - burned)
            if limit <= 0:
                raise ValueError("O teste por objeto atingiu sua cota local de bytes.")
            code, headers, _, size = http_get(PORTS[destination], uri, limit=limit, digest=digest,
                                               first_byte=mark, timeout=12 if self.wan else 3, cancel=job.check)
            burned += size
            ended = time.monotonic()
            total = (ended-began)*1000
            body_ms = (ended-first)*1000 if first is not None else None
            cache = headers.get("x-cache-status")
            ok = code == 200 and size > 0 and (expected is None or cache == expected)
            row = {"path":uri, "object":uri.rsplit("/",1)[-1], "destination":destination,
                   "observed_edge":headers.get("x-edge-id"), "request_id":headers.get("x-request-id"),
                   "phase":phase, "requested":True, "demand_id":str(len(rows)), "attempt":1,
                   "status":code, "cache_status":cache, "bytes":size, "sha256":digest.hexdigest(),
                   "kind":"segment", "completed_ms":(ended-started)*1000, "total_ms":total,
                   "first_body_ms":(first-began)*1000 if first is not None else None,
                   "body_bps":size*8000/body_ms if body_ms is not None and body_ms >= 2 else None,
                   "total_bps":size*8000/total if total else None, "lateness_ms":None,
                   "error":None if ok else "unexpected-response", "cancelled":False}
            rows.append(row)
            if not ok:
                raise RuntimeError(f"Objeto indisponível ou cache divergente: HTTP {code}, cache {cache or 'ausente'}.")
            return row

        try:
            if condition == "D":
                job.update("warming")
                warm = fetch("MISS","warm")
                write_json(part/"warm.json", [warm])
                if self.wan:
                    self.seal_wan(job, part)
            job.update("running", wan_demand_start=self.wan_status())
            start_utc, started = utc(), time.monotonic()
            expected = {"A": (None,None), "B": ("DISABLED","DISABLED"),
                        "C": ("MISS","HIT"), "D": ("HIT","HIT")}[condition]
            first = fetch(expected[0], "demand")
            job.update(live={"recent":[first], "groups":{}, "delivery":{}})
            second = fetch(expected[1], "demand")
            if first["sha256"] != second["sha256"] or condition == "D" and warm["sha256"] != first["sha256"]:
                raise RuntimeError("As leituras do mesmo objeto divergiram em SHA-256.")
        finally:
            write_json(part/"manifest.json", {"planned_count":2,"demand_window_ms":(time.monotonic()-started)*1000,
                                               "method":"two-get-same-object","object":uri})
            write_json(part/"events.json", [{"action":"demand_start","timestamp_utc":start_utc},
                                            {"action":"finish","timestamp_utc":utc()}])
            (part/"requests.jsonl").write_text("".join(json.dumps(row)+"\n" for row in rows))
            summary = render_report(part)
            job.update(live={"recent":[row for row in rows if row["phase"] == "demand"], "groups":{},
                             "delivery":{destination:{"cache":summary["cache_states"],"attempts":summary["attempts"],
                                                      "errors":summary["failed_attempts"],"bytes":summary["successful_bytes"],
                                                      "aggregate_bps":summary["aggregate_bps"]}}})

    def run_round(self, job, index):
        part = job.root / f"r{index}"
        part.mkdir()
        started = utc()
        suffix = job.id + "-" + str(index)
        models = {}
        network = None
        tcp_start = None
        browser_demand_stopped = None
        w2 = job.spec.get("w2")
        recipe = None
        if w2 and w2 != "prepare" and (not self.netem or not self.capabilities.get("available")):
            raise RuntimeError("A W2 exige NetEm para confirmar a topologia e o estado das filas.")
        try:
            job.update("preparing", round=index, live=None, network_events=[])
            job.check()
            condition = job.spec["condition"]
            if condition == "R" and not self.wan:
                self.docker.dc("restart", "-t", "3", "portal", timeout=30)
                deadline = time.monotonic()+25
                while True:
                    job.check()
                    try:
                        view = self.controller_dashboard()
                        if view["catalogue_age_s"] is not None and all(
                            edge["delivery"]["state"] == "up" for edge in view["edges"]
                        ):
                            break
                    except OSError:
                        pass
                    if time.monotonic() >= deadline:
                        raise RuntimeError("Controller reiniciado não ficou pronto.")
                    job.cancel.wait(.35)
            self.preflight(job)
            write_json(job.root / "inventory.json", self.inventory)
            zone = "off" if condition == "B" else "lab_" + suffix.replace("-", "_") if condition in ("C", "D", "R") else "hls"
            prepared = self.require_prepared(job.spec) if job.spec.get("prepared_id") else None
            if prepared:
                zone = prepared.get("zone") or "lab_" + prepared["id"] + "_1"
            if w2 == "prepare":
                recipe = self.w2_recipe(job.spec)
                resume = recipe is not None
                if not recipe:
                    recipe = {"zone":zone, "scope":self.prepared_scope, "objects":{}, "windows":[], "ready":False,
                              "plan":{key:job.spec["browser_plan"][key] for key in PREPARED_PLAN_KEYS}}
                zone = recipe["zone"]
                lease = read_json(self.root/"wan/lease.json", {})
                if not self.wan_status()["open"] or any(row["lease"] == lease.get("id") for row in recipe["windows"]):
                    raise ValueError("A preparação fracionada aguarda uma nova janela WAN autorizada.")
                recipe["windows"].append({"lease":lease["id"], "run_id":job.id, "before":self.wan_status(), "gets":[]})
            cache = self.apply_cache(zone, reuse=bool(prepared) or bool(recipe and resume),
                                     prepare=bool(job.spec.get("prepare_only")),
                                     extended=bool(w2 and job.spec["browser_plan"]["play_seconds"] == 120))
            write_json(part / "cache.json", {"effective": cache, "condition": condition, "utc": utc()})
            job.check()
            if job.spec.get("object_demo"):
                self.demonstrate_object(job, part)
                return
            raw = job.spec["load"]
            trace = None
            if job.spec["mode"] == "scientific":
                planning = part / "planning"
                planning.mkdir()
                self.run_engine(job, suffix+"-plan", raw, planning, plan=True)
                trace = read_json(planning / "trace.json")
                models = self.remote_corpus(trace, job) if self.wan else corpus(trace, self.fixture / "public", job.check)
                write_json(part / "corpus.json", models)
            if condition in ("D", "R"):
                job.update("warming")
                if recipe:
                    if not Preparation(self, job, part, recipe).run():
                        return
                elif prepared:
                    if self.wan:
                        self.seal_wan(job, part)
                    self.reuse_player(job, part, prepared)
                elif job.spec.get("browser_plan"):
                    self.prepare_player(job, part)
                else:
                    self.warm(job, part, trace, models)
                if self.wan and not job.spec.get("browser_plan"):
                    self.seal_wan(job, part)
            if job.spec.get("prepare_only"):
                return
            pool = self.reset_connection_pools(job.check) if job.spec["mode"] == "scientific" else None
            write_json(part / "baseline.json", {"utc": utc(), "cache": cache, "health": self.inventory,
                                               "connections": pool,
                                               "objects_prepared": sum(row["phase"] == "warm"
                                                                       for row in read_json(part / "warm.json", []))})
            # Preparação, warm-up e retirada dos pools terminam em baseline.
            if self.netem and job.spec["schema_version"] == 2:
                network = job.timeline = NetworkRound(self.netem, job, part)
                try:
                    network.prepare()
                except ERRORS as error:
                    network.error = note(error)
                    network.event("error", detail=network.error)
                    raise
            job.check()
            loss_links = {row["link"] for row in job.spec["network_plan"] if row["loss_pct"] > 0}
            if network and (loss_links or job.spec["load"]["name"].startswith("053-e04-")):
                roles = ("generator", "edge1", "edge2") if loss_links else ("edge1", "generator")
                tcp_start = self.netem.tcp_retransmissions(roles)
            if network:
                network.release()
            epoch = network.epoch if network else None
            if epoch is None and job.spec.get("browser_plan"):
                epoch = {"utc": utc(), "monotonic_s": time.monotonic()}
            if w2:
                job.w2 = Demand(self, job, part, prepared)
                job.w2.start()
            job.update("running", demand_epoch=epoch, wan_demand_start=self.wan_status())
            if raw["groups"]:
                self.run_engine(job, suffix, raw, part, frozen=trace)
            if job.spec["browser"] or network and network.plan:
                # O navegador e a agenda podem continuar após a última tentativa virtual.
                deadline = (network.epoch["monotonic_s"] + network.limit if network
                            else time.monotonic() + raw["global_limits"]["duration_s"])
                while time.monotonic() < deadline:
                    job.check()
                    if job.w2:
                        if job.browser_finished.is_set():
                            network.browser_ended = True
                            break
                        job.w2.step()
                    if job.spec.get("prepared_id") and not job.spec["network_plan"] and job.browser_finished.is_set():
                        if network:
                            network.browser_ended = True
                        break
                    job.cancel.wait(min(.15, max(0, deadline-time.monotonic())))
            if job.spec.get("browser_plan"):
                browser_demand_stopped = utc()
                job.update("stopping")
                deadline = time.monotonic()+5
                while time.monotonic() < deadline and not read_json(job.root/"browser.json", []):
                    job.check()
                    job.cancel.wait(.2)
                if not w2 and not any(row.get("terminal_status") == "ended" and
                           (row["metrics"].get("active_seconds") or 0) >= 4 for row in read_json(job.root/"browser.json", [])):
                    raise RuntimeError("O roteiro não comprovou o fim do recorte e ao menos quatro segundos de reprodução efetiva.")
            if tcp_start is not None:
                counts = self.netem.tcp_retransmissions(tcp_start)
                write_json(part/"tcp.json", {"method": "namespace /proc/net/snmp",
                           "baseline": tcp_start, "final": counts, "observed_utc": utc(),
                           "retransmissions": {key: counts[key]-value for key,value in tcp_start.items()}})
            if condition == "R":
                view = self.controller_dashboard()
                decisions = [row for row in view["decisions"] if row["run_id"] == suffix]
                write_json(part / "routing.json", {"decisions": decisions, "edges": view["edges"],
                                                  "settings": view["settings"]})
        finally:
            demand_stopped = utc()
            job.update("stopping")
            network_error = None
            if job.w2:
                try:
                    job.w2.finish()
                except ERRORS as error:
                    network_error = error
            if network:
                try:
                    network.finish()
                except ERRORS as error:
                    network_error = error
                finally:
                    job.timeline = None
            server_logs(self.docker, started, part)
            if self.wan:
                meter = self.wan_status()
                write_json(part/"wan.json", meter)
                if recipe and recipe["windows"] and recipe["windows"][-1]["run_id"] == job.id:
                    recipe["windows"][-1]["after"] = meter
                    write_json(self.w2_file, recipe)
                    write_json(part/"preparation.json", recipe)
                job.update(wan_demand_end=meter)
            epoch = job.state.get("demand_epoch")
            browser_window = ((epoch["utc"], job.spec["load"]["global_limits"]["duration_s"],
                               browser_demand_stopped or demand_stopped)
                              if self.wan and job.spec.get("browser_plan") and epoch else None)
            outcome = attribution(part, job.spec, models, browser_sessions=read_json(job.root/"browser.json", []),
                                  browser_window=browser_window)
            summary = read_json(part / "summary.json")
            job.state["rounds"].append({"index": index, "summary": summary, "attribution": outcome, "offload": None})
            job.update()
            if network_error:
                raise network_error
        if job.w2:
            reasons = job.w2.assess(meter)
            if reasons:
                raise RuntimeError("W2 requer revisão: " + "; ".join(reasons))
        if network and not read_json(part / "network.json").get("complete"):
            raise RuntimeError("O tratamento de rede não cobriu a janela declarada.")
        if job.spec["mode"] == "scientific" and (outcome.get("demand_key") is None or
                outcome["cache_observed_expected"] is False):
            raise RuntimeError("A demanda ou o estado efetivo do cache não satisfaz o protocolo congelado.")

    def run_job(self, job):
        collector = threading.Thread(target=self.sampling, args=(job,))
        collector.start()
        wan_switch_started = False
        state, reason = "failed", None
        restored = False
        try:
            if self.wan:
                job.update("preparing")
                self.block_direct_origin()
                if any(sum(edge["sessions"].values()) for edge in self.controller_dashboard()["edges"]):
                    raise RuntimeError("Encerre as sessões de streaming antes da execução WAN.")
                job.check()
                if job.spec.get("prepared_id"):
                    # Bloqueia no gateway antes de conectar os Edges de ensaio.
                    write_json(self.root/"wan/sealed.json", {"run_id":job.id, "utc":utc()})
                if self.netem:
                    errors = self.netem.stop_helpers()
                    if errors:
                        raise RuntimeError(f"Auxiliares do uso normal ainda ativos: {errors}")
                wan_switch_started = True
                self.inventory = self.docker.switch_wan(metered=True)
                job.log("wan_path", mode="metered", topology=self.inventory)
                if self.netem:
                    self.netem = Lab(self.netem.work, project=self.docker.project, wan=True)
                    self.attach_netem()
                if not any(job.spec.get(key) for key in ("prepared_id","prepare_only","object_demo")):
                    self.warm_wan_catalogue(job)
            for index in range(1, job.spec["repetitions"] + 1):
                self.run_round(job, index)
            job.check()
            state = "completed"
        except Cancelled as exc:
            state, reason = "cancelled", str(exc)
        except ERRORS as exc:
            state, reason = ("cancelled" if job.cancel.is_set() else "failed"), note(exc)
        finally:
            job.update("stopping")
            try:
                if self.wan and (self.docker.metered or wan_switch_started):
                    if self.netem:
                        if self.netem.state.exists():
                            self.netem.reset()
                        errors = self.netem.stop_helpers()
                        if errors:
                            raise RuntimeError(f"Encerramento dos auxiliares incompleto: {errors}")
                    self.clear_cache_selection()
                    self.inventory = self.docker.switch_wan(metered=False)
                    (self.root/"wan/sealed.json").unlink(missing_ok=True)
                    self.cache_state = {"edge-01": "hls", "edge-02": "hls"}
                    job.log("wan_path", mode="https-direct", topology=self.inventory)
                    if self.netem:
                        self.attach_direct_netem()
                elif not self.wan:
                    self.apply_cache("hls")
                restored = True
            except ERRORS as exc:
                state, reason = "failed", "Restauração pendente: " + note(exc)
                self.stop_flag.set()
            finally:
                job.collect_stop.set()
                collector.join()
                net_restored = not self.netem or not self.netem.state.exists()
                if not net_restored:
                    state, reason = "failed", "Restauração NetEm pendente. Use serve --recover."
                    self.stop_flag.set()
                if (state == "completed" and job.spec.get("prepare_only") and
                    job.state.get("preparation", {}).get("stage") != "awaiting_window"):
                    try:
                        self.remember_preparation(job)
                    except ERRORS as exc:
                        state, reason = "failed", note(exc)
                if state == "completed" and (prior := job.spec.get("baseline_id")):
                    root = self.public / "runs" / prior
                    base_state = read_json(root / "state.json", {})
                    if base_state.get("state") == "completed" and base_state.get("condition") == "A":
                        for row in job.state["rounds"]:
                            base = read_json(root / f"r{row['index']}" / "attribution.json")
                            row["offload"] = offload(base, row["attribution"])
                job.update(state, reason=reason, active_engine=None, ended_utc=utc(), cache_restored=restored,
                           network_restored=net_restored)

    def handle(self, raw):
        data = command(raw)
        op = data["op"]
        if op == "wan-open":
            return self.wan_open(data.get("payload"))
        if op.startswith("quick-"):
            payload = data["payload"]
            if op == "quick-release":
                self.quick.restore("all", payload["session"], release=True)
                return self.quick.snapshot()
            if self.worker and self.worker.is_alive():
                raise ValueError("O Runner está executando uma rodada. Use os controles da rodada exploratória.")
            if op == "quick-network":
                return {"network": self.quick.apply(payload)}
            if op == "quick-clients":
                return self.quick.set_clients(payload)
            self.quick.restore(payload["tool"])
            if payload["tool"] in ("all", "clients"):
                self.quick.stop_clients()
            return self.quick.snapshot()
        if op == "submit":
            if data["scenario"]["environment"] != self.environment:
                raise ValueError("Cenário de outro ambiente.")
            if data["scenario"].get("prepared_id"):
                self.require_prepared(data["scenario"])
            elif self.wan and not self.wan_status()["open"]:
                raise ValueError("Abra uma janela WAN antes de executar.")
            if self.worker and self.worker.is_alive():
                raise ValueError("Já existe execução no laboratório.")
            if self.quick.network or self.quick.engine:
                raise ValueError("Restaure a rede e encerre os clientes rápidos antes da rodada.")
            supports_network(data["scenario"]["network_plan"], self.capabilities)
            self.job = Job(self.root, data["scenario"])
            self.worker = threading.Thread(target=self.run_job, args=(self.job,))
            self.worker.start()
            return {"id": self.job.id}
        if not self.job or self.job.id != data["run_id"]:
            raise ValueError("Execução não está ativa.")
        job = self.job
        plan = job.spec.get("browser_plan")
        if op == "browser-playing":
            if not job.w2 or job.state["state"] != "running" or job.cancel.is_set() or (
                    job.browser_session != data["payload"]["session_id"]):
                raise ValueError("O playing não pertence à sessão W2 admitida.")
            job.w2.record_playing(data["payload"]["playing_utc"])
            return {"recorded": True}
        if op == "browser-start":
            with job.lock:
                if not self.wan or not plan or job.state["state"] != "running" or job.cancel.is_set():
                    raise ValueError("Reprodução WAN indisponível nesta rodada.")
                if job.browser_session is not None:
                    raise ValueError("Esta rodada já recebeu um Play. Para repetir, abra uma nova rodada.")
                epoch = job.state.get("demand_epoch")
                if not epoch or job.spec["load"]["global_limits"]["duration_s"] - (
                    time.monotonic() - epoch["monotonic_s"]
                ) < plan["play_seconds"] + BROWSER_START_MARGIN_S:
                    raise ValueError("Tempo insuficiente para iniciar o recorte. Execute uma nova rodada.")
                if not self.docker.metered or not self.wan_status().get("sealed"):
                    raise ValueError("A saída WAN não foi selada para a reprodução.")
                job.browser_session = data["payload"]["session_id"]
                job.log("browser_started", session_id=job.browser_session)
                return {"admitted": True}
        if op == "browser":
            if not job.spec["browser"] or job.state["state"] not in {"running", "stopping", *TERMINAL}:
                raise ValueError("Reprodução não autorizada no plano.")
            if self.wan and plan and job.browser_session != data["payload"]["session_id"]:
                raise ValueError("Sessão do player sem reserva para esta rodada.")
            if plan and any(data["payload"].get(actual) != plan[expected] for actual, expected in
                            (("source_id", "edge"), ("media_id", "media_id"), ("media_version", "version"),
                             ("requested_quality", "quality"))):
                raise ValueError("A sessão registrada não corresponde ao plano aquecido.")
            data_file = job.root / "browser.json"
            values = read_json(data_file, [])
            if any(row["session_id"] == data["payload"]["session_id"] for row in values):
                return {"recorded": True}
            if len(values) >= 12:
                raise ValueError("Limite de sessões reais desta rodada.")
            values.append({"utc": utc(), **data["payload"]})
            write_json(data_file, values)
            job.log("browser_observed", session_id=data["payload"]["session_id"])
            if data["payload"].get("terminal_status") in ("ended", "stopped", "error", "autoplay-blocked"):
                job.browser_finished.set()
            return {"recorded": True}
        if not self.worker.is_alive():
            raise ValueError("Execução não está ativa.")
        if op == "cancel":
            job.log("cancel_requested")
            job.cancel.set()
            return {"state": "stopping", "id": job.id}
        if job.spec["mode"] != "exploratory" or job.state["state"] != "running":
            raise ValueError("Alterações exigem rodada exploratória em execução.")
        if job.spec.get("w2"):
            raise ValueError("O tratamento W2 está congelado. Use Cancelar para interromper.")
        if op in ("network-apply", "network-reset"):
            if not job.timeline:
                raise ValueError("Intervenções exigem schema 2 e Runner com NetEm.")
            profile = data.get("payload")
            playback = job.spec.get("browser_plan")
            if playback and profile and (profile["link"] != "client-" + playback["edge"] or profile["direction"] != "reverse"):
                raise ValueError("O ensaio ABR permite intervir apenas no enlace de entrega do Edge selecionado.")
            supports_network([profile] if profile else [], self.capabilities)
            job.timeline.enqueue(profile)
            job.log("network_intervention_queued", requested_profile=profile)
            return {"queued": True}
        if self.wan and op in ("add", "resize"):
            raise ValueError("A janela WAN moderada fixa o consumidor no plano.")
        params = {"id": job.state["active_engine"], "group": data["group"]}
        if op == "add":
            params["payload"] = data["payload"]
        if op == "resize":
            params["payload"] = {"clients": data["count"]}
        result = self.pipe.call(op, **params)
        job.log("group_"+op, group=data["group"], command=data, engine_id=params["id"])
        job.update(live=result)
        return result

    def drain(self):
        for file in sorted((self.root / "inbox").glob("*.json"))[:32]:
            token = file.stem
            if not ID.fullmatch(token):
                continue
            try:
                fd = os.open(file, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
                with os.fdopen(fd, "rb") as stream:
                    if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                        raise ValueError("Mensagem fora do spool regular.")
                    raw = stream.read(MAX_JSON+1024)
                    if len(raw) > MAX_JSON:
                        raise ValueError("Mensagem longa demais.")
                    result = self.handle(json.loads(raw))
                outcome = {"status": "accepted", "result": result}
            except ERRORS as exc:
                outcome = {"status": "rejected", "error": note(exc)}
            write_json(self.receipts / file.name, {**outcome, "receipt": token, "utc": utc()})
            file.unlink(missing_ok=True)

    def interrupted(self):
        return [file for file in (self.public / "runs").glob("*/state.json")
                if read_json(file, {}).get("state") in ACTIVE]

    def recover(self, pending):
        for file in pending:
            data = read_json(file)
            engine = data.get("active_engine")
            if engine:
                try:
                    self.pipe.call("cancel", id=engine)
                except Rejected as error:
                    if error.status != 404:
                        raise
                part = file.parent / f"r{data.get('round', 1)}"
                part.mkdir(exist_ok=True)
                try:
                    store = part / "planning" if engine.endswith("-plan") else part
                    store.mkdir(exist_ok=True)
                    self.collect_engine(engine, store)
                except subprocess.CalledProcessError:
                    pass
            self.apply_cache("hls")
            artifact = file.parent / f"r{data.get('round', 1)}" / "network.json"
            network = read_json(artifact)
            if network is not None:
                network.update(complete=False, restored=True, error="Executor interrompido.")
                network["events"].append({"event": "recovered", "utc": utc()})
                # O artefato não recebe hash de tratamento utilizável para comparações.
                network["effective_fingerprint"] = None
                write_json(artifact, network)
            events = read_json(file.parent / "events.json", [])
            events.append({"utc": utc(), "state": "failed", "reason": "Executor interrompido antes da conclusão."})
            write_json(file.parent / "events.json", events)
            data.update(state="failed", reason=events[-1]["reason"], active_engine=None, cache_restored=True, network_restored=True,
                        ended_utc=utc())
            write_json(file, data)

    def clear_cache_selection(self):
        for edge in ("edge1", "edge2"):
            for directory in ("selection", "zones"):
                (self.root / edge / "config" / directory / "run.conf").unlink(missing_ok=True)

    def attach_netem(self):
        ids = {role: row["id"] for role, row in self.docker.ids.items()}
        if self.wan:
            ids["origin"] = ids.pop("wan")
        self.netem.attach(ids, str(self.fixture))

    def attach_direct_netem(self):
        self.netem = Lab(self.netem.work, project=self.docker.project, wan=True, wan_direct=True)
        try:
            self.attach_netem()
        except ERRORS as error:
            self.capabilities = {"available":False, "baseline_verified":False, "reason":note(error)}
            self.netem.stop_helpers()
            print("NetEm indisponível no acesso local aos Edges.", file=sys.stderr, flush=True)

    def setup_netem(self, active):
        work = self.root / "netem"
        work.mkdir(mode=0o700, exist_ok=True)
        journal = read_json(work / "profile.json", {})
        direct = bool(self.wan and journal.get("owner", "").startswith("quick-"))
        self.netem = Lab(work, project=self.docker.project, wan=bool(self.wan), wan_direct=direct)
        if active and self.netem.state.exists():
            # Reutiliza o journal e os namespaces que sobreviveram ao SIGKILL.
            self.netem.reset()
        elif not active and self.netem.state.exists():
            errors = self.netem.stop_helpers()
            if errors:
                raise RuntimeError(f"Auxiliares ainda ativos: {errors}")
            # Sem serviços nem auxiliares, o namespace antigo já foi destruído.
            self.netem.state.rename(work / f"retired-{uuid4().hex[:8]}.json")
        errors = self.netem.stop_helpers()
        if errors:
            raise RuntimeError(f"Auxiliares da geração anterior: {errors}")

    def serve(self, *, recovery=False, build=True, netem=False):
        with (self.root / "executor.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            pending = self.interrupted()
            old_netem = (self.root / "netem" / "profile.json").exists()
            if (pending or old_netem) and not recovery:
                raise ValueError("Há execução interrompida. Use serve --recover no mesmo workspace.")
            previous_quick = read_json(self.quick.journal, {}) or read_json(self.quick.admission, {})
            self.quick.close_admission()
            self.status(False)
            active = bool(self.docker.dc("ps", "-q").stdout.split())
            if active and not recovery:
                raise ValueError("Projeto já ativo. Use recuperação explícita.")
            controlled = False
            try:
                controlled = True
                if netem or old_netem or active and (self.root / "netem").is_dir():
                    self.setup_netem(active)
                if self.wan:
                    self.clear_cache_selection()
                    self.docker.initialize(build, active=active)
                elif not active:
                    self.docker.initialize(build)
                self.inventory = self.docker.verify()
                if self.wan:
                    (self.root/"wan/sealed.json").unlink(missing_ok=True)
                self.pipe = Pipe(self.docker)
                ready = time.monotonic() + 60
                while True:
                    try:
                        self.pipe.call("health")
                        if http_get(self.docker.portal_port, "/healthz", limit=256)[0] != 200:
                            raise RuntimeError("Portal ainda indisponível.")
                        break
                    except (Rejected, OSError, RuntimeError):
                        if time.monotonic() > ready:
                            raise
                        time.sleep(.25)
                if previous_quick and ID.fullmatch(previous_quick.get("run_id", "")):
                    self.quick.engine = previous_quick["run_id"]
                    self.quick.stop_clients()
                if pending:
                    self.recover(pending)
                if netem and self.wan:
                    try:
                        self.capabilities = self.netem.capabilities(attached=False)
                        self.attach_direct_netem()
                    except ERRORS as error:
                        self.capabilities["reason"] = note(error)
                        self.netem = None
                        print("NetEm indisponível; o uso normal continua.", file=sys.stderr, flush=True)
                elif netem:
                    self.attach_netem()
                    self.capabilities = self.netem.capabilities()
                print(f"Laboratório local http://127.0.0.1:{self.docker.portal_port} · {self.root}", flush=True)
                while not self.stop_flag.is_set():
                    self.status()
                    self.drain()
                    self.quick.tick()
                    self.stop_flag.wait(.2)
            finally:
                try:
                    if self.worker and self.worker.is_alive():
                        self.job.cancel.set()
                        self.worker.join()
                    self.quick.restore()
                    self.quick.stop_clients()
                    self.status(False)
                    if self.pipe:
                        self.pipe.close()
                finally:
                    if controlled:
                        try:
                            if self.netem:
                                errors = self.netem.stop_helpers()
                                if errors:
                                    raise RuntimeError(f"Parada de auxiliares incompleta: {errors}")
                        finally:
                            self.docker.stop()


def note(error):
    if isinstance(error, subprocess.CalledProcessError):
        return (error.stderr or error.stdout or str(error)).strip()[-350:]
    return str(error)[:500]


def atomic_text(path, text):
    temp = path.with_suffix(".tmp")
    temp.write_text(text)
    temp.replace(path)


def await_file(path, timeout, predicate):
    deadline = time.monotonic()+timeout
    while time.monotonic() < deadline:
        found = read_json(path)
        if found is not None and predicate(found):
            return found
        time.sleep(.2)
    raise TimeoutError(f"Prazo esgotado para {path.name}.")


def cli():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="op", required=True)
    init = sub.add_parser("init")
    init.add_argument("workspace")
    source = init.add_mutually_exclusive_group(required=True)
    source.add_argument("--fixture")
    source.add_argument("--wan-origin")
    init.add_argument("--portal-port", type=int, default=8090)
    serve = sub.add_parser("serve")
    serve.add_argument("workspace")
    serve.add_argument("--recover", action="store_true")
    serve.add_argument("--no-build", action="store_true")
    serve.add_argument("--netem", action="store_true", help="Habilita perfis locais na bridge do laboratório.")
    consent = sub.add_parser("wan-open")
    consent.add_argument("workspace")
    for key, value in WAN_DEFAULT.items():
        consent.add_argument("--" + key, type=int, default=value)
    submit = sub.add_parser("submit")
    submit.add_argument("workspace")
    submit.add_argument("scenario")
    submit.add_argument("--wait", action="store_true")
    for name in ("status", "cancel", "export", "group", "network"):
        task = sub.add_parser(name)
        task.add_argument("workspace")
        task.add_argument("id")
        if name == "export":
            task.add_argument("part")
            task.add_argument("file")
        if name == "network":
            task.add_argument("action", choices=("apply", "reset"))
            task.add_argument("profile", nargs="?")
        if name == "group":
            task.add_argument("action", choices=("add", "resize", "stop"))
            task.add_argument("group")
            task.add_argument("value", nargs="?")
    args = parser.parse_args()
    root = Path(args.workspace).resolve()
    if args.op == "init":
        print(workspace(root, args.fixture, args.wan_origin, args.portal_port))
        return
    if args.op == "serve":
        runner = Runner(root)
        for mark in (signal.SIGINT, signal.SIGTERM):
            signal.signal(mark, lambda *_args: runner.stop_flag.set())
        runner.serve(recovery=args.recover, build=not args.no_build, netem=args.netem)
        return
    if args.op in ("status", "export"):
        if not ID.fullmatch(args.id):
            parser.error("ID inválido.")
        run = root / "public" / "runs" / args.id
        if args.op == "status":
            print(json.dumps(read_json(run / "state.json"), ensure_ascii=False))
        else:
            if not re.fullmatch(r"run|r[1-3]", args.part) or not re.fullmatch(r"[a-z]+(?:-[a-z]+)*\.(json|jsonl|csv)", args.file):
                parser.error("Artefato fora do contrato.")
            target = (run if args.part == "run" else run / args.part) / args.file
            sys.stdout.buffer.write(target.read_bytes())
        return
    if not heartbeat_fresh(root / "public"):
        raise ValueError("Executor local indisponível.")
    if args.op == "wan-open":
        data = {"op": "wan-open", "payload": {key: getattr(args, key) for key in WAN_DEFAULT}}
    elif args.op == "submit":
        data = {"op": "submit", "scenario": read_json(Path(args.scenario))}
    elif args.op == "network":
        data = {"op": "network-" + args.action, "run_id": args.id}
        if args.action == "apply":
            if not args.profile:
                parser.error("Informe o perfil JSON.")
            data["payload"] = read_json(Path(args.profile))
        elif args.profile:
            parser.error("Reset não recebe perfil.")
    elif args.op == "group":
        data = {"op": args.action, "run_id": args.id, "group": args.group}
        if args.action == "add":
            data["payload"] = read_json(Path(args.value))
        if args.action == "resize":
            data["count"] = int(args.value)
    else:
        data = {"op": "cancel", "run_id": args.id}
    token = send(root / "inbox", data)
    receipt = await_file(root / "public" / "receipts" / (token+".json"), 30, lambda row: True)
    print(json.dumps(receipt, ensure_ascii=False), flush=True)
    if receipt["status"] != "accepted":
        raise SystemExit(1)
    if args.op == "cancel" or args.op == "submit" and args.wait:
        run_id = receipt["result"]["id"]
        state = await_file(root / "public" / "runs" / run_id / "state.json", 900, lambda row: row["state"] in TERMINAL)
        print(json.dumps(state, ensure_ascii=False))
        if state["state"] == "failed":
            raise SystemExit(1)


if __name__ == "__main__":
    try:
        cli()
    except ERRORS as error:
        sys.exit(note(error))
