
"""Planejamento determinístico, grupos e ciclo de vida do gerador."""
import asyncio
from collections import Counter, deque
from contextlib import AsyncExitStack
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import platform
import random
import resource

import aiohttp

from . import hls
from .http import NetworkError, Transport, require_lab
from .report import dump, render
from .routing import Routing


def utc():
    return datetime.now(timezone.utc).isoformat()


def cpu_seconds():
    usage = resource.getrusage(resource.RUSAGE_SELF)
    return usage.ru_utime + usage.ru_stime


def rss_bytes():
    for line in Path("/proc/self/status").read_text().splitlines():
        if line.startswith("VmRSS:"):
            return int(line.split()[1]) * 1024
    return None


def rng(seed, group, number, purpose):
    key = f"{seed}/{group}/{number}/{purpose}".encode()
    return random.Random(int.from_bytes(hashlib.sha256(key).digest()[:8], "big"))


def asset_key(asset):
    return asset.media_id, asset.version, asset.profile


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def make_plan(group, number, seed, library, selected_at=0):
    r = rng(seed, group.id, number, "asset")
    weights = [rank**-group.zipf_alpha for rank in range(1,len(group.assets)+1)] if group.popularity == "zipf" else None
    asset = r.choices(group.assets, weights, k=1)[0]
    manifests, segments = library[asset_key(asset)]
    arrival = group.offset_s if selected_at == 0 else selected_at
    if group.arrival == "gradual":
        arrival += group.spread_s * (number-1) / max(1, group.clients-1) if selected_at == 0 else group.spread_s/max(1,group.clients)
    elif group.arrival == "random":
        arrival += rng(seed,group.id,number,"arrival").uniform(0,group.spread_s)
    mode = group.pacing if group.workload in ("mixed","directed") else group.workload
    objects = []
    media_time = 0.0
    sequence = 0

    def item(path, when, kind, duration=None, checksum=None):
        objects.append(dict(path=path, at_s=None if when is None else round(when,6), kind=kind,
                            extinf_s=duration, expected_sha=checksum))

    for path, manifest in manifests:
        item(path, arrival if mode != "saturation" else None, "manifest", checksum=hashlib.sha256(manifest).hexdigest())
    while len(objects) < group.max_requests:
        for path, duration in segments:
            relative = sequence*group.interval_s if mode == "burst" else max(0,media_time-group.prefetch_s)
            if len(objects) >= group.max_requests or (mode != "saturation" and relative >= group.duration_s):
                break
            item(path, None if mode == "saturation" else arrival + relative, "segment", duration)
            media_time += duration
            sequence += 1
        else:
            if group.loop and len(objects) < group.max_requests:
                continue
        break
    return {"client_id": f"{group.id}-{number:04d}", "group_id": group.id,
            "asset": asset.model_dump(), "arrival_s": round(arrival,6), "objects": objects}


class Run:
    def __init__(self, run_id, scenario, directory, trace=None, *, plan_only=False, wan_quick=False, sealed_origin=None):
        self.id = run_id
        self.scenario = scenario
        require_lab()
        root = Path(directory)
        self.execution_lock = (root/".execution.lock").open("a")
        try:
            fcntl.flock(self.execution_lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError as error:
            self.execution_lock.close()
            raise ValueError("O gerador já tem uma execução ativa.") from error
        self.directory = root/run_id
        try:
            self.directory.mkdir(mode=0o700, parents=False, exist_ok=False)
        except OSError:
            self.execution_lock.close()
            raise
        self.trace_in = trace
        self.plan_only = plan_only
        self.wan_quick = wan_quick
        self.sealed_origin = sealed_origin
        # routing_wan_frozen_v2: somente a demanda científica R, já planejada.
        self.routing_wan_frozen_v2 = (
            os.getenv("EXPERIMENT_WAN") == "1"
            and not self.plan_only and not self.wan_quick and not self.sealed_origin
            and self.trace_in is not None and self.scenario.mode == "frozen"
            and any(g.destination == "automatic" for g in self.scenario.groups)
            and all(g.destination in ("automatic", "edge-01", "edge-02")
                    for g in self.scenario.groups)
        )
        self.delivery = {}
        self.recent = deque(maxlen=48)
        self.finalized = False
        self.library = {}
        self.plans = []
        self.events = []
        self.activity = deque(maxlen=64)
        self.groups = {}
        self.loop = asyncio.get_running_loop()
        self.clock = self.loop.time
        self.started = self.clock()
        self.changed = asyncio.Event()
        self.lock = asyncio.Lock()
        self.status = "preparing"
        self.active_run = None
        self.transport = None
        self.routing = None
        self.samples = []
        self.edit_task = None
        self.start_wall = utc()
        self.epoch = None
        self.reason = None
        self.rows = 0

    def event(self, action, **fields):
        row = dict(id=f"{self.id}:{len(self.events)+1}", run_id=self.id, action=action,
                   timestamp_utc=utc(), offset_ms=round((self.clock()-self.started)*1000,4), **fields)
        self.events.append(row)
        if action in ("client_enter", "client_leave", "route_assigned", "route_reassigned"):
            # A URL interna e o manifesto já constam no registro bruto do gerador.
            self.activity.append({k: v for k, v in row.items() if k not in ("base_url", "manifest_path")})

    def record(self, row):
        self.rows += 1
        self.output.write(json.dumps({"run_id":self.id,"scenario":self.scenario.name,"seed":self.scenario.seed,**row})+"\n")
        self.output.flush()
        if row["phase"] == "demand" and row["requested"]:
            self.recent.append({key: row.get(key) for key in ("completed_ms", "destination", "observed_edge",
                "client_id", "request_id", "status", "cache_status", "first_body_ms", "total_ms", "body_bps", "bytes", "error", "kind")}
                | {"object": row["path"].rsplit("/", 1)[-1]})
            point = row["destination"]
            delivery = self.delivery.setdefault(point, {"attempts": 0, "bytes": 0, "errors": 0,
                                                        "cancelled": 0, "cache": Counter()})
            delivery["attempts"] += 1
            delivery["bytes"] += row["bytes"]
            delivery["errors"] += bool(row["error"] and not row["cancelled"])
            delivery["cancelled"] += row["cancelled"]
            delivery["cache"][row["cache_status"] or "unavailable"] += 1
        group = self.groups.get(row.get("group_id"))
        if group:
            client = group["clients"].get(row["client_id"])
            if client:
                client["attempts"] += int(row["requested"])
                client["bytes"] += row["bytes"]
                if client.get("route") and row.get("decision_id") == client["route"]["decision_id"]:
                    self.routing.metric(client["route"], row, client["samples"])

    async def control(self, path, destination="origin"):
        context = {"phase":"preflight","demand_id":None,"group_id":None,"client_id":None}
        if self.routing_wan_frozen_v2:
            if destination not in ("edge-01", "edge-02"):
                raise NetworkError("routing-sealed-preflight-origin-forbidden")
            context["routing_require_hit"] = True
        return await self.transport.get(destination,path,context,planning=True)

    async def prepare(self, spec):
        for asset in spec.assets:
            key = asset_key(asset)
            if key not in self.library:
                if self.wan_quick or self.sealed_origin or self.routing_wan_frozen_v2:
                    # As tuplas mídia/versão/perfil foram validadas na admissão.
                    # Inspeciona o VOD real pelo próprio Edge sem uma cópia do catálogo.
                    mode = "fixed" if asset.profile == "fixed" else "adaptive"
                    manifest = "index.m3u8" if mode == "fixed" else "master.m3u8"
                    library = {(asset.media_id, asset.version):
                               (f"/videos/{asset.media_id}/{asset.version}/{manifest}", mode)}
                    edge = "edge-01" if spec.destination == "automatic" else spec.destination
                    self.library[key] = await hls.inspect(asset, library, lambda path: self.control(path, edge))
                else:
                    self.library[key] = await hls.inspect(asset,self.catalog,self.control)

    def add_initial(self, spec):
        self.groups[spec.id] = {"spec":spec,"target":spec.clients,"clients":{},"cohort":[],
                                "next":1,"stopped":False}

    def allocate(self, group, amount, at, launch=True):
        for _ in range(amount):
            number=group["next"]
            group["next"] += 1
            plan=make_plan(group["spec"],number,self.scenario.seed,self.library,at)
            self.plans.append(plan)
            client={"state":"starting","attempts":0,"bytes":0,"error":None,"task":None,"plan":plan}
            group["clients"][plan["client_id"]] = client
            group["cohort"].append(plan["client_id"])
            if launch:
                self.launch(group,client)

    def launch(self, group, client):
        client["task"]=asyncio.create_task(self.consume(group["spec"],client))
        client["task"].add_done_callback(lambda _task: self.changed.set())

    async def consume(self, group, client):
        plan = client["plan"]
        arrival = self.epoch + plan["arrival_s"]
        base_deadline = min(arrival + group.duration_s, self.started + self.scenario.global_limits.duration_s)
        route = None
        reporter = None
        entered = False
        identity = {**plan['asset'], 'group_id': group.id, 'client_id': plan['client_id']}
        samples = []
        client["route"] = None
        client["samples"] = samples
        try:
            async with asyncio.timeout_at(base_deadline) as timer:
                await asyncio.sleep(max(0, arrival - self.clock()))
                if group.destination != "origin" and self.routing:
                    route = await self.routing.open(group, plan)
                    client["route"] = route
                    reporter = asyncio.create_task(self.routing.maintain(route, samples))
                elif group.destination == "automatic":
                    raise NetworkError("controller-required")
                destination = route["edge_id"] if route else group.destination
                timer.reschedule(min(base_deadline, self.epoch + self.scenario.cap(destination).duration_s))
                client["state"] = "active"
                entered = True
                self.event("client_enter", **identity, edge_id=destination, session_id=route["session_id"] if route else None,
                           decision_id=route["decision_id"] if route else None, policy=route["policy"] if route else "manual")
                moved = False
                for order, item in enumerate(plan["objects"], 1):
                    target = None if item["at_s"] is None else self.epoch + item["at_s"]
                    if target is not None:
                        await asyncio.sleep(max(0, target - self.clock()))
                    context = {
                        "phase": "demand", "group_id": group.id, "client_id": plan["client_id"],
                        "demand_id": f'{plan["client_id"]}:{order}', "kind": item["kind"],
                        "media_id": plan["asset"]["media_id"], "version": plan["asset"]["version"],
                        "representation": plan["asset"]["profile"], "extinf_s": item["extinf_s"],
                        "planned_ms": None if target is None else self.transport.offset(target),
                        "session_id": route["session_id"] if route else None,
                        "decision_id": route["decision_id"] if route else None, "route_retry": 0,
                    }
                    try:
                        await self.transport.get(destination, item["path"], context, expected_sha=item["expected_sha"])
                    except NetworkError as error:
                        if (self.wan_quick or not route or moved or group.destination != "automatic" or
                                not (error.retry or str(error) == "http-404")):
                            raise
                        await self.routing.report(route, samples)
                        samples.clear()
                        await self.reassign(group, plan, route, error)
                        moved = True
                        destination = route["edge_id"]
                        timer.reschedule(min(base_deadline, self.epoch + self.scenario.cap(destination).duration_s))
                        await self.transport.get(destination, item["path"],
                                                 {**context, "decision_id": route["decision_id"], "route_retry": 1},
                                                 expected_sha=item["expected_sha"])
                client["state"] = "completed"
        except TimeoutError:
            client.update(state="completed", error="duration-limit")
        except NetworkError as error:
            client.update(state="failed", error=str(error))
        except asyncio.CancelledError:
            client["state"] = "cancelled"
            raise
        finally:
            if entered:
                self.event("client_leave", **identity, edge_id=route["edge_id"] if route else destination,
                           session_id=route["session_id"] if route else None, state=client["state"],
                           decision_id=route["decision_id"] if route else None, policy=route["policy"] if route else "manual")
            if reporter:
                reporter.cancel()
                await asyncio.gather(reporter, return_exceptions=True)
            if route:
                try:
                    await self.routing.report(route, samples)
                finally:
                    await self.routing.close(route)

    async def reassign(self, group, plan, route, last_failure):
        for delay in (0, 1.5, 1.5, 1.5, 1.5):
            await asyncio.sleep(delay)
            try:
                await self.routing.reassign(route, group, plan)
                return
            except NetworkError as error:
                if str(error) != "controller-http-409":
                    raise
        raise last_failure

    def tasks(self):
        return [client["task"] for g in self.groups.values() for client in g["clients"].values()
                if client["task"] is not None and not client["task"].done()]

    def snapshot(self):
        groups={}
        for key,g in self.groups.items():
            counts=Counter(c["state"] for c in g["clients"].values())
            groups[key] = dict(configured=g["target"], destination=g["spec"].destination,
                               workload=g["spec"].workload, stopped=g["stopped"],
                               **{name:counts[name] for name in ("starting","active","completed","failed","cancelled")},
                               routes=dict(Counter(
                                   (c.get("route") or {}).get("edge_id", g["spec"].destination)
                                   for c in g["clients"].values() if c["state"] == "active"
                               )),
                               attempts=sum(c["attempts"] for c in g["clients"].values()),
                               bytes=sum(c["bytes"] for c in g["clients"].values()),
                               errors=dict(Counter(c["error"] for c in g["clients"].values() if c["error"])))
        elapsed = None if self.epoch is None else max(.001, self.clock() - self.epoch)
        delivery = {point: {**row, "aggregate_bps": None if elapsed is None else row["bytes"]*8/elapsed}
                    for point, row in self.delivery.items()}
        return {"run_id": self.id, "status": self.status, "reason": self.reason,
                "groups": groups, "records": self.rows, "recent": list(self.recent), "delivery": delivery,
                "started_utc": self.start_wall, "activity": list(self.activity), "finalized": self.finalized}

    def guard(self):
        if self.scenario.mode != "exploratory" or self.status != "running":
            raise ValueError("Alteração permitida apenas em execução exploratória ativa.")

    async def cancel_clients(self, clients):
        tasks=[]
        for client in clients:
            task=client["task"]
            if task and not task.done():
                client["state"]="cancelled"
                task.cancel()
                tasks.append(task)
        await asyncio.gather(*tasks,return_exceptions=True)

    async def resize(self, key, count, stop=False):
        async with self.lock:
            self.guard()
            group=self.groups[key]
            old=group["target"]
            if group["stopped"] and not stop:
                raise ValueError("Grupo encerrado.")
            cohort = group["cohort"]
            if self.wan_quick and key == "quick":
                # Vagas ativas, não o histórico. O relatório continua retendo
                # todos os clientes encerrados, e não há reposição automática.
                cohort = [cid for cid in cohort if group["clients"][cid]["state"] in ("starting", "active")]
                old = len(cohort)
            if old == count and (not stop or group["stopped"]):
                group["cohort"] = cohort
                group["target"] = count
                return
            self.scenario.check_capacity([(g["spec"].destination,count if name==key else g["target"])
                                          for name,g in self.groups.items()])
            if count > old and len(self.plans) + count-old > 60:
                raise ValueError("Limite de admissões históricas.")
            group["cohort"] = cohort
            if count > old:
                self.allocate(group,count-old,self.clock()-self.epoch)
                selected=group["cohort"][old:]
            else:
                selected=group["cohort"][count:]
                del group["cohort"][count:]
            group["target"]=count
            group["stopped"]=stop
            self.event("stop_group" if stop else "resize",group_id=key,before=old,after=count,clients=selected)
            if count < old:
                await self.cancel_clients([group["clients"][name] for name in reversed(selected)])
            self.changed.set()

    async def add_group(self, spec):
        async with self.lock:
            self.guard()
            if self.sealed_origin and (spec.destination not in ("edge-01", "edge-02") or spec.loop):
                raise ValueError("O gerador selado aceita apenas Edge fixo e demanda sem loop.")
            if spec.id in self.groups:
                if self.groups[spec.id]["spec"] == spec:
                    return
                raise ValueError("ID de grupo já utilizado.")
            if len(self.groups) >= 10 or len(self.plans)+spec.clients > 60:
                raise ValueError("Limite histórico de grupos/clientes.")
            self.scenario.check_capacity([(g["spec"].destination,g["target"]) for g in self.groups.values()]
                                         + [(spec.destination,spec.clients)])
            self.edit_task = asyncio.current_task()
            try:
                async with asyncio.timeout_at(self.started+self.scenario.global_limits.duration_s):
                    await self.prepare(spec)
            finally:
                self.edit_task = None
            self.guard()
            self.add_initial(spec)
            self.allocate(self.groups[spec.id],spec.clients,self.clock()-self.epoch)
            self.event("add_group",group_id=spec.id,group=spec.model_dump())
            self.changed.set()

    def sample(self, lag=None):
        self.samples.append(dict(offset_ms=round((self.clock()-self.started)*1000,4),
                                 cpu_s=cpu_seconds(),rss_bytes=rss_bytes(),loop_lag_ms=lag))

    async def monitor(self):
        while True:
            mark=self.clock()
            await asyncio.sleep(.25)
            self.sample(max(0,(self.clock()-mark-.25)*1000))

    async def execute(self):
        try:
            return await self._execute()
        finally:
            self.execution_lock.close()

    async def _execute(self):
        self.event("start")
        self.sample()
        monitor=asyncio.create_task(self.monitor())
        with (self.directory/"requests.jsonl").open("w",encoding="utf-8") as output:
            self.output=output
            async with AsyncExitStack() as stack:
                self.transport = await stack.enter_async_context(Transport(self.scenario, self.record, self.started, wan_quick=self.wan_quick,
                                                                     sealed_origin=self.sealed_origin))
                try:
                    async with asyncio.timeout_at(self.started+self.scenario.global_limits.duration_s):
                        if any(group.destination == "automatic" for group in self.scenario.groups) and os.getenv("LOAD_CONTROLLER") != "1":
                            raise ValueError("O destino automatic requer o overlay local do Controller.")
                        origin_only_quick = self.wan_quick and all(
                            group.destination == "origin" for group in self.scenario.groups)
                        if (os.getenv("LOAD_CONTROLLER") == "1" and not self.plan_only
                                and not self.sealed_origin and not origin_only_quick):
                            self.routing = await stack.enter_async_context(Routing(self))
                        self.catalog={} if self.wan_quick or self.sealed_origin or self.routing_wan_frozen_v2 else await hls.catalogue(lambda path:self.control(path,"catalog"))
                        for spec in self.scenario.groups:
                            await self.prepare(spec)
                            self.add_initial(spec)
                            self.allocate(self.groups[spec.id],spec.clients,0,launch=False)
                        if self.trace_in is not None and self.trace_in != self.plans:
                            raise ValueError("Trace congelado diverge do plano recompilado.")
                        self.initial_digest=digest(self.plans)
                        if not self.plan_only:
                            await self.demand()
                        self.status = "completed"
                except TimeoutError:
                    self.status,self.reason=("completed","duration-limit") if self.epoch else ("failed","preflight-timeout")
                except asyncio.CancelledError:
                    self.status = "cancelled"
                except (KeyError,TypeError,ValueError,NetworkError) as error:
                    self.status,self.reason="failed",str(error)
                finally:
                    if self.edit_task is not None:
                        self.edit_task.cancel()
                    async with self.lock:
                        pass
                    await self.cancel_clients([c for g in self.groups.values() for c in g["clients"].values()])
                    monitor.cancel()
                    await asyncio.gather(monitor,return_exceptions=True)
        elapsed = round((self.clock()-self.epoch)*1000,4) if self.epoch is not None else None
        self.event("finish",status=self.status)
        self.sample()
        dump(self.directory/"trace.json",self.plans)
        dump(self.directory/"events.json",self.events)
        dump(self.directory/"resources.json",self.samples)
        dump(self.directory/"clients.json",[
            dict(client_id=cid,group_id=gid,state=c["state"],error=c["error"],attempts=c["attempts"],bytes=c["bytes"])
            for gid,g in self.groups.items() for cid,c in g["clients"].items()
        ])
        dump(self.directory/"manifest.json",{
            "runtime":{"python":platform.python_version(),"aiohttp":aiohttp.__version__},
            "schema_version":1,"run_id":self.id,"scenario":self.scenario.model_dump(),"started_utc":self.start_wall,
            "ended_utc":utc(),"demand_window_ms":elapsed,
            "planned_count":sum(len(p["objects"]) for p in self.plans) if self.epoch is not None else 0,
            "trace_sha256":digest(self.plans),"initial_trace_sha256":getattr(self,"initial_digest",None),
            "peak_inflight_gets":self.transport.peak,"bytes_admitted":self.transport.total,
            "bytes_by_destination":self.transport.used,"generator_peak_rss_kib":resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
            "active_at_close":self.transport.active,"state":self.snapshot(),
        })
        result = render(self.directory)
        self.finalized = True
        return result

    async def demand(self):
        self.epoch = self.clock()
        self.status = "running"
        self.event("demand_start", trace_sha256=self.initial_digest)
        for group in self.groups.values():
            for client in group["clients"].values():
                self.launch(group, client)
        while self.tasks() or self.scenario.mode == "exploratory":
            self.changed.clear()
            await self.changed.wait()
