"""Contrato v1. As únicas interfaces modificáveis pertencem à bridge de laboratório."""
from dataclasses import dataclass
import json
import math

IPS = {"origin": "10.229.44.2", "edge1": "10.229.44.3", "edge2": "10.229.44.4",
       "generator": "10.229.44.6", "ingress": "10.229.44.8"}
CLIENT = ("generator", "ingress")
LINKS = {
    "client-edge-01": (CLIENT, ("edge1",)),
    "client-edge-02": (CLIENT, ("edge2",)),
    "client-origin": (CLIENT, ("origin",)),
    "edge-01-origin": (("edge1",), ("origin",)),
    "edge-02-origin": (("edge2",), ("origin",)),
}
FIELDS = {"schema_version", "link", "direction", "delay_ms", "jitter_ms", "distribution",
          "loss_pct", "rate_mbps", "queue_packets", "duration_s", "offset_s", "seed"}


@dataclass(frozen=True)
class Profile:
    values: dict

    @property
    def shaped(self):
        return any(self.values[key] for key in ("delay_ms", "loss_pct", "rate_mbps"))

    def endpoints(self):
        peers = {}
        a, b = LINKS[self.values["link"]]
        for sense, (sources, destinations) in (("forward", (a, b)), ("reverse", (b, a))):
            if self.values["direction"] in ("both", sense):
                for source in sources:
                    peers[source] = [IPS[dest] for dest in destinations]
        return peers

    def netem(self):
        p = self.values
        args = ["limit", str(p["queue_packets"])]
        if p["delay_ms"]:
            args += ["delay", f'{p["delay_ms"]}ms']
        if p["jitter_ms"]:
            args += [f'{p["jitter_ms"]}ms']
            if p["distribution"] != "uniform":
                args += ["distribution", p["distribution"]]
        if p["loss_pct"]:
            args += ["loss", "random", f'{p["loss_pct"]}%']
        if p["rate_mbps"]:
            value = p["rate_mbps"]
            rate = f"{int(value)}mbit" if value == int(value) else f"{round(value*1000)}kbit"
            args += ["rate", rate]
        if p["seed"] is not None:
            args += ["seed", str(p["seed"])]
        return args

    def verify_options(self, actual):
        p = self.values
        delay = actual.get("delay", {})
        loss = actual.get("loss-random", {})
        rate = actual.get("rate", {})
        return (actual.get("limit") == p["queue_packets"]
                and math.isclose(delay.get("delay", 0), p["delay_ms"] / 1000, abs_tol=1e-6)
                and math.isclose(delay.get("jitter", 0), p["jitter_ms"] / 1000, abs_tol=1e-6)
                and math.isclose(loss.get("loss", 0), p["loss_pct"] / 100, abs_tol=1e-6)
                and math.isclose(rate.get("rate", 0), (p["rate_mbps"] or 0) * 125000, abs_tol=1))


def read_profile(path):
    if path.stat().st_size > 4096:
        raise ValueError("Perfil acima de 4096 bytes.")
    return validate_profile(json.loads(path.read_text()))


def validate_profile(p):
    if not isinstance(p, dict) or set(p) != FIELDS or type(p["schema_version"]) is not int or p["schema_version"] != 1:
        raise ValueError("Campos inválidos no schema de perfil v1.")
    if (not isinstance(p["link"], str) or p["link"] not in LINKS
            or p["direction"] not in ("forward", "reverse", "both")
            or p["distribution"] not in ("uniform", "normal")):
        raise ValueError("Enlace, direção ou distribuição desconhecidos.")
    for field, low, high in (("delay_ms", 0, 1000), ("jitter_ms", 0, 300), ("loss_pct", 0, 10),
                             ("duration_s", 1, 180), ("rate_mbps", .5, 100), ("offset_s", 0, 120)):
        value = p[field]
        if field == "rate_mbps" and value is None:
            continue
        if type(value) not in (int, float) or not low <= value <= high:
            raise ValueError(f"{field} fora da faixa {low}–{high}.")
    for field, low, high in (("queue_packets", 20, 10000), ("seed", 0, 2**32-1)):
        value = p[field]
        if value is None and field == "seed":
            continue
        if type(value) is not int or not low <= value <= high:
            raise ValueError(f"{field} fora da faixa {low}–{high}.")
    if p["rate_mbps"] is not None and not math.isclose(p["rate_mbps"]*1000, round(p["rate_mbps"]*1000)):
        raise ValueError("A taxa precisa ser representável em kbit/s.")
    if p["jitter_ms"] > p["delay_ms"] or (not p["jitter_ms"] and p["distribution"] != "uniform"):
        raise ValueError("A distribuição de jitter requer atraso base coerente.")
    if p["seed"] is not None and not (p["jitter_ms"] or p["loss_pct"]):
        raise ValueError("Seed só se aplica a um perfil estocástico.")
    return Profile(dict(p))
