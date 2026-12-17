"""Intervenções locais e reversíveis fora do ciclo das campanhas."""
from collections import deque
from datetime import datetime, timezone
import os
import subprocess
import time
from uuid import uuid4

from experiment_docker import Rejected
from lab.contract import read_json, write_json
from lab.netem_profile import Profile
from wan_gateway import MIB

ERRORS = (RuntimeError, OSError, ValueError, subprocess.SubprocessError)


def quick_wan_limits():
    limits = {}
    for key, default, low, high in (
        ("attempts", 120, 1, 120), ("mib", 96, 1, 120), ("window_s", 720, 60, 720),
        ("clients", 4, 1, 8), ("duration_s", 120, 10, 120),
    ):
        value = int(os.getenv("MINICDN_QUICK_WAN_" + key.upper(), default))
        if not low <= value <= high:
            raise ValueError(f"Limite WAN rápido fora da faixa: {key}.")
        limits[key] = value
    return limits


class Quick:
    def __init__(self, runner):
        self.runner = runner
        self.owner = None
        self.expires = None
        self.network = None
        self.network_events = deque(maxlen=64)
        self.engine = None
        self.clients = None
        self.target = 0
        self.last_clients = None
        self.wan_limits = quick_wan_limits() if runner.wan else None
        self.selection = None
        self.next_poll = 0.0
        self.error = None

    def snapshot(self):
        wan = self.runner.wan_status() if self.wan_limits else None
        budget = None if wan is None else {**self.wan_limits,
            "attempts_left": max(0, min(wan["attempt_limit"], self.wan_limits["attempts"]) - wan["attempts"]),
            "bytes_left": max(0, min(wan["byte_limit"], self.wan_limits["mib"] * MIB) - wan["bytes"]),
            "window_left_s": wan["seconds_left"]}
        return {"network":self.network, "network_events":list(self.network_events),
                "clients":self.clients, "last_clients":self.last_clients,
                "target":self.target, "error":self.error, "wan_budget":budget, "selection":self.selection}

    def record_network(self, event, network):
        epoch = time.time()
        self.network_events.append({
            "id": uuid4().hex, "type": event,
            "utc": datetime.fromtimestamp(epoch, timezone.utc).isoformat(),
            "profile": network["profile"], "tool": network["tool"], "session_id": network["session"],
        })
        return epoch

    def restore(self, tool="all", session=None, *, release=False):
        if not self.network or tool not in ("all", self.network["tool"]):
            return
        if release and (session is None or session != self.network["session"]):
            return
        if not self.runner.netem.reset(self.owner)["restored"]:
            raise RuntimeError("A fila pertence a outra operação.")
        self.record_network("network_restored", self.network)
        self.network = self.owner = self.expires = None

    def apply(self, data):
        runner = self.runner
        if not runner.netem or not runner.capabilities.get("baseline_verified"):
            raise ValueError("NetEm indisponível neste ambiente.")
        profile = Profile(data["profile"])
        p = profile.values
        origin_latency = (data["tool"] == "lat" and p["rate_mbps"] is None and p["delay_ms"] > 0)
        origin_bandwidth = (data["tool"] == "band" and p["rate_mbps"] is not None
                            and 0.5 <= p["rate_mbps"] <= 20
                            and p["direction"] == "reverse" and p["delay_ms"] == 0)
        origin_quick = (runner.wan == "https://origin.example.invalid"
                        and not runner.docker.metered
                        and (runner.inventory or {}).get("edge_path") == "https-direct"
                        and p["link"] == "client-origin" and not p["jitter_ms"]
                        and not p["loss_pct"] and (origin_latency or origin_bandwidth))
        if runner.wan and p["link"] not in ("client-edge-01", "client-edge-02") and not origin_quick:
            raise ValueError("Este enlace não passa pela bridge controlada durante o uso HTTPS direto.")
        old = self.network
        owner = "quick-" + uuid4().hex[:24]
        changing_rate = (
            old and old["profile"]["rate_mbps"] and profile.values["rate_mbps"] and
            all(value == old["profile"][key] for key, value in profile.values.items() if key != "rate_mbps")
        )
        try:
            if changing_rate:
                runner.netem.change_rate(Profile(old["profile"]), profile, self.owner, owner)
            else:
                self.restore()
                runner.netem.apply(profile, owner)
        except ERRORS:
            # change_rate e apply restauram em caso de falha. Se restar um
            # journal, bloqueie novas alterações e deixe o Runner recuperá-lo.
            if not runner.netem.state.exists():
                if self.network:
                    self.record_network("network_restored", self.network)
                self.network = self.owner = self.expires = None
            else:
                runner.stop_flag.set()
            raise
        self.owner = owner
        self.expires = time.monotonic() + profile.values["duration_s"]
        self.network = {**data, "confirmed_epoch": self.record_network("network_applied", data),
                        "expires_epoch": time.time() + profile.values["duration_s"]}
        return self.network

    @property
    def admission(self):
        return self.runner.root/"wan"/"quick-active.json"

    @property
    def journal(self):
        return self.runner.root/"quick-engine.json"

    def arm_wan(self, engine, selection):
        runner = self.runner
        if (runner.docker.metered or (runner.inventory or {}).get("edge_path") != "https-direct" or
                runner.wan_status()["sealed"]):
            raise ValueError("Clientes rápidos exigem o perfil HTTPS direto com o gateway disponível.")
        if selection["destination"] == "origin" and runner.wan != "https://origin.example.invalid":
            raise ValueError("Origin direto ainda nao autorizado para clientes WAN rapidos.")
        now = time.time()
        quota = self.wan_limits
        lease_path = self.admission.with_name("lease.json")
        lease = read_json(lease_path, {})
        if now >= lease.get("deadline", 0):
            window = {"attempts":quota["attempts"],"mib":quota["mib"],"seconds":quota["window_s"]}
            write_json(lease_path, {"id":uuid4().hex,"opened":now,"deadline":now+window["seconds"],"limits":window})
        state = runner.wan_status()
        if not state.get("open") or state["attempts"] >= min(state["attempt_limit"], quota["attempts"]) or state["bytes"] >= min(state["byte_limit"], quota["mib"] * MIB) - 65536:
            raise ValueError("Orcamento WAN esgotado. Aguarde a janela expirar; Restaurar nao renova a cota.")
        write_json(self.admission, {"run_id":engine,"expires":now+quota["duration_s"],
                                    "attempts":quota["attempts"],"mib":quota["mib"],
                                    "destination":selection["destination"],"asset":selection["asset"]})

    def close_admission(self):
        if self.wan_limits:
            self.admission.unlink(missing_ok=True)

    def resize_clients(self, *, explicit=False):
        if self.clients and self.clients.get("status") == "running":
            group = self.clients.get("groups", {}).get("quick", {})
            live = group.get("active", 0) + group.get("starting", 0)
            if group.get("configured") != self.target or (explicit and self.wan_limits and live != self.target):
                self.clients = self.runner.pipe.call("resize", id=self.engine, group="quick",
                                                     payload={"clients":self.target})

    def set_clients(self, data):
        runner = self.runner
        if not data["count"]:
            return self.stop_clients()
        limit = self.wan_limits["clients"] if self.wan_limits else 8
        duration = self.wan_limits["duration_s"] if self.wan_limits else 120
        if data["count"] > limit:
            raise ValueError(f"A operação permite até {limit} clientes rápidos.")
        if self.engine and self.clients and self.clients.get("finalized"):
            self.stop_clients()
        selection = {key: data[key] for key in ("destination", "policy", "asset")}
        if self.engine:
            if selection != self.selection:
                raise ValueError("Restaure os clientes antes de mudar mídia, destino ou política.")
            self.target = data["count"]
            self.resize_clients(explicit=True)
        else:
            engine = uuid4().hex[:24]
            scenario = {"schema_version":1, "name":"clientes-rapidos", "mode":"exploratory", "seed":46,
                        "retries":2 if self.wan_limits else 0, "retry_delay_s":2.0,
                        "timeout_s":15 if self.wan_limits else 4,
                        "global_limits":{"clients":limit,
                                         "connections":4,
                                         "rps":10,"mib":96 if self.wan_limits else 64,"duration_s":duration},
                        "groups":[{"id":"quick","clients":data["count"],"destination":data["destination"],
                                   "policy":data["policy"],"assets":[data["asset"]],"workload":"paced",
                                   "arrival":"simultaneous","duration_s":duration,"max_requests":64}]}
            if self.wan_limits:
                self.arm_wan(engine, selection)
            self.engine = engine
            self.selection = selection
            self.target = data["count"]
            try:
                write_json(self.journal, {"run_id":engine})
                self.clients = runner.pipe.call("start", payload={"run_id":engine,"scenario":scenario,
                                                                 "wan_quick":bool(self.wan_limits)})
            except ERRORS:
                self.close_admission()
                try:
                    self.stop_clients()
                except ERRORS as cleanup:
                    self.error = str(cleanup)[:220]
                raise
        return {"clients":self.clients, "target":self.target}

    def stop_clients(self):
        self.close_admission()
        self.target = 0
        if self.engine:
            try:
                result = self.runner.pipe.call("cancel", id=self.engine)
            except Rejected as error:
                if error.status != 404:
                    raise
                result = None
            if result is not None:
                directory = self.runner.root / "quick-runs" / self.engine
                directory.mkdir(parents=True, exist_ok=True)
                self.runner.collect_engine(self.engine, directory)
                self.last_clients = result
            self.journal.unlink(missing_ok=True)
            self.engine = self.selection = None
            self.clients = result
        if self.clients and self.clients.get("finalized"):
            self.clients = None
        return {"clients":self.clients, "target":self.target}

    def tick(self):
        if self.expires is not None and time.monotonic() >= self.expires:
            self.restore()
        if self.engine and time.monotonic() >= self.next_poll:
            self.next_poll = time.monotonic() + 1
            try:
                self.clients = self.runner.pipe.call("status", id=self.engine)
                if self.clients.get("finalized"):
                    self.stop_clients()
                else:
                    self.resize_clients()
                self.error = None
            except Rejected as error:
                if error.status == 404:
                    self.stop_clients()
                self.error = str(error)[:220]
            except ERRORS as error:
                self.error = str(error)[:220]
