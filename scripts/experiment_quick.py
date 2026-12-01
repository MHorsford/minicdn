"""Intervenções locais e reversíveis fora do ciclo das campanhas."""
import subprocess
import time
from uuid import uuid4

from lab.netem_profile import Profile

ERRORS = (RuntimeError, OSError, ValueError, subprocess.SubprocessError)


class Quick:
    def __init__(self, runner):
        self.runner = runner
        self.owner = None
        self.expires = None
        self.network = None
        self.engine = None
        self.clients = None
        self.selection = None
        self.next_poll = 0.0
        self.error = None

    def snapshot(self):
        return {"network": self.network, "clients": self.clients, "error": self.error}

    def restore(self, tool="all", session=None, *, release=False):
        if not self.network or tool not in ("all", self.network["tool"]):
            return
        if release and (session is None or session != self.network["session"]):
            return
        if not self.runner.netem.reset(self.owner)["restored"]:
            raise RuntimeError("A fila pertence a outra operação.")
        self.network = self.owner = self.expires = None

    def apply(self, data):
        runner = self.runner
        if not runner.netem or not runner.capabilities.get("baseline_verified"):
            raise ValueError("NetEm indisponível neste ambiente.")
        profile = Profile(data["profile"])
        if runner.wan and profile.values["link"] not in ("client-edge-01", "client-edge-02"):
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
                self.network = self.owner = self.expires = None
            else:
                runner.stop_flag.set()
            raise
        self.owner = owner
        self.expires = time.monotonic() + profile.values["duration_s"]
        self.network = {**data, "confirmed_epoch": time.time(),
                        "expires_epoch": time.time() + profile.values["duration_s"]}
        return self.network

    def set_clients(self, data):
        runner = self.runner
        if not data["count"]:
            return self.stop_clients()
        if runner.wan:
            raise ValueError("Clientes rápidos exigem o Origin de laboratório. Na WAN use uma rodada com saída contabilizada.")
        if self.engine and self.clients and self.clients.get("finalized"):
            self.stop_clients()
        selection = {key: data[key] for key in ("destination", "policy", "asset")}
        if self.engine:
            if selection != self.selection:
                raise ValueError("Restaure os clientes antes de mudar mídia, destino ou política.")
            self.clients = runner.pipe.call("resize", id=self.engine, group="quick", payload={"clients":data["count"]})
        else:
            engine = uuid4().hex[:24]
            scenario = {"schema_version":1, "name":"clientes-rapidos", "mode":"exploratory", "seed":46, "retries":0,
                        "global_limits":{"clients":8,"connections":4,"rps":10,"mib":32,"duration_s":120},
                        "groups":[{"id":"quick","clients":data["count"],"destination":data["destination"],
                                   "policy":data["policy"],"assets":[data["asset"]],"workload":"paced",
                                   "arrival":"simultaneous","duration_s":120,"max_requests":64}]}
            self.clients = runner.pipe.call("start", payload={"run_id":engine,"scenario":scenario})
            self.engine = engine
            self.selection = selection
        return {"clients":self.clients}

    def stop_clients(self):
        if self.engine:
            result = self.runner.pipe.call("cancel", id=self.engine)
            directory = self.runner.root / "quick-runs" / self.engine
            directory.mkdir(parents=True, exist_ok=True)
            self.runner.collect_engine(self.engine, directory)
            self.engine = self.selection = None
            self.clients = result
        if self.clients and self.clients.get("finalized"):
            self.clients = None
        return {"clients":self.clients}

    def tick(self):
        if self.expires is not None and time.monotonic() >= self.expires:
            self.restore()
        if self.engine and time.monotonic() >= self.next_poll:
            self.next_poll = time.monotonic() + 1
            try:
                self.clients = self.runner.pipe.call("status", id=self.engine)
                if self.clients.get("finalized"):
                    self.stop_clients()
                self.error = None
            except ERRORS as error:
                self.error = str(error)[:220]
