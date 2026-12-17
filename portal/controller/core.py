"""Estado local, elegibilidade e reserva em uma única seção crítica."""
from collections import Counter, deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from statistics import median
import asyncio
import time
from uuid import uuid4

from .monitor import EdgeLog, Health
from .policies import pick
from .settings import NODES


class Unavailable(ValueError):
    pass


@dataclass
class EdgeState:
    process: Health = field(default_factory=Health)
    delivery: Health = field(default_factory=Health)
    counters: tuple | None = None
    counters_at: float | None = None
    rps: float | None = None
    resets: int = 0

    def update_counters(self, counters, now):
        self.rps = None
        if counters is None:
            self.counters = self.counters_at = None
            return
        if self.counters is not None and now > self.counters_at:
            if counters[1] >= self.counters[1]:
                self.rps = (counters[1] - self.counters[1]) / (now - self.counters_at)
            else:
                self.resets += 1
        self.counters, self.counters_at = counters, now


@dataclass
class Session:
    id: str
    kind: str
    spec: object
    manifest: str
    edge: str
    decision: dict
    touched: float
    opened_utc: str
    state: str = "reserved"
    moves: int = 0
    route_changed_at: float = 0.0
    optimization_pairs: deque = field(default_factory=lambda: deque(maxlen=2))
    optimizations: int = 0
    metric_times: deque = field(default_factory=deque)
    request_ids: set = field(default_factory=set)


class Controller:
    def __init__(self, settings, log_directory="/observability", clock=time.monotonic):
        self.settings = settings
        self.clock = clock
        self.lock = asyncio.Lock()
        self.stop = asyncio.Event()
        self.catalogue = {}
        self.catalogue_at = None
        self.edges = {edge: EdgeState() for edge in NODES}
        self.logs = {edge: EdgeLog(f"{log_directory}/{edge}/access.jsonl", edge) for edge in NODES}
        self.sessions = {}
        self.direct_players = {}
        self.decisions = deque(maxlen=128)
        self.probes = {(kind, edge): deque(maxlen=64) for kind in ("browser", "generator") for edge in NODES}
        self.transfers = {key: deque(maxlen=1500) for key in self.probes}
        self.cursor = 0
        self.ordinal = 0

    def update_edge(self, edge, process, delivery, counters, now):
        item = self.edges[edge]
        item.process.update(process, now, self.settings)
        item.delivery.update(delivery, now, self.settings)
        item.update_counters(counters, now)

    def expire(self, now):
        # Tombstones de encerramento impedem que uma pulsação atrasada reabra a sessão.
        self.direct_players = {key: row for key, row in self.direct_players.items()
                               if now - row["touched"] < max(40, 2 * self.settings.expiry_s)}
        for session in self.sessions.values():
            if session.state not in ("ended", "expired") and now - session.touched >= self.settings.expiry_s:
                session.state = "expired"
        self.sessions = {key: session for key, session in self.sessions.items()
                         if session.state not in ("ended", "expired") or now - session.touched < 120}

    def node_health(self, key, now):
        item = self.edges[key]
        process, delivery = [probe.status(now, self.settings.window_s) for probe in (item.process, item.delivery)]
        return process, delivery

    def class_path_down(self, edge, kind, now):
        fresh = [row for row in self.probes[kind, edge] if now - row[0] <= self.settings.window_s]
        failures = self.settings.failures
        return len(fresh) >= failures and not any(row[1] for row in fresh[-failures:])

    def direct_live(self, now):
        return (row for row in self.direct_players.values()
                if row["state"] != "ended" and now - row["touched"] < self.settings.expiry_s)

    def presence(self, spec, now):
        old = self.direct_players.get(spec.session_id)
        if old and (spec.sequence <= old["sequence"] or old["state"] == "ended"):
            return {"status": "ok"}
        if not old and len(self.direct_players) >= 4000:
            raise Unavailable("Limite de presença atingido.")
        self.direct_players[spec.session_id] = {"source": spec.source, "state": spec.state,
            "sequence": spec.sequence, "touched": now}
        return {"status": "ok"}

    def browser_counts(self, now):
        counts = {"origin": 0, **{edge: 0 for edge in NODES}}
        for session in self.sessions.values():
            if session.kind == "browser" and session.state not in ("ended", "expired") and now - session.touched < self.settings.expiry_s:
                counts[session.edge] += 1
        for row in self.direct_live(now):
            counts[row["source"]] += 1
        return counts

    def counts(self, edge):
        return dict(Counter(session.state for session in self.sessions.values()
                            if session.edge == edge and session.state not in ("ended", "expired")))

    def observers(self, edge, kind, now):
        window = self.settings.window_s
        probes = [row for row in self.probes[kind, edge] if now - row[0] <= window]
        latency = [row[2] for row in probes if row[1]]
        transfers = [(stamp, row) for stamp, row in self.transfers[kind, edge] if now - stamp <= window]
        failures = sum(row.outcome != "ok" for _, row in transfers)
        bucketed = {}
        for _, row in transfers:
            if (row.outcome == "ok" and row.segment and row.cache == "HIT" and
                    row.request_id and row.bytes and row.body_ms and row.body_ms >= .1):
                # Faixas de tamanho por potências de dois, mesma classe, representação e HIT.
                key = f"{row.profile or 'fixed'}/HIT/2^{row.bytes.bit_length()-1}"
                bucketed.setdefault(key, []).append(row.bytes * 8000 / row.body_ms)
        return {
            "latency_ms": median(latency) if latency else None,
            "probe_n": len(probes), "probe_errors": len(probes) - len(latency),
            "probe_age_s": None if not probes else now - probes[-1][0],
            "transfer_n": len(transfers), "transfer_errors": failures,
            "transfer_age_s": None if not transfers else now - transfers[-1][0],
            "failure_ratio": failures / len(transfers) if len(transfers) >= self.settings.min_flow_samples else None,
            "timeouts": sum(row.outcome == "timeout" for _, row in transfers),
            "ttfb_ms": sample_median(row.ttfb_ms for _, row in transfers if row.outcome == "ok"),
            "total_ms": sample_median(row.total_ms for _, row in transfers if row.outcome == "ok"),
            "flows": {key: [median(data), len(data)] for key, data in bucketed.items()
                      if len(data) >= self.settings.min_flow_samples},
        }

    def leave(self, session, now):
        if session.state not in ("ended", "expired"):
            session.state, session.touched = "ended", now

    def reserve(self, kind, spec, now):
        if spec.continuous and (kind != "browser" or spec.policy != "adaptive" or spec.target):
            raise ValueError("Reavaliação contínua exige sessão automática adaptativa de navegador.")
        if self.catalogue_at is None or now - self.catalogue_at > self.settings.window_s:
            raise Unavailable("Catálogo local indisponível ou vencido.")
        publication = self.catalogue.get((spec.media_id, spec.version))
        if publication is None or spec.profile not in publication[1] or (kind == "generator" and spec.profile == "auto"):
            raise ValueError("Mídia, versão ou representação fora do catálogo.")
        if (spec.policy == "manual") != bool(spec.target):
            raise ValueError("O destino é obrigatório exclusivamente na política manual.")
        if len(self.sessions) >= 4000:
            raise Unavailable("Limite do registro de sessões atingido.")
        sid = uuid4().hex
        route, decision = self.select(sid, kind, spec, spec.allowed_edges, now)
        session = Session(sid, kind, spec, publication[0], route, decision, now, utc())
        session.route_changed_at = now
        self.sessions[sid] = session
        return self.route(session)

    def select(self, sid, kind, spec, allowed, now, previous=None):
        candidates = {}
        rejected = {}
        for edge in NODES:
            process, delivery = self.node_health(edge, now)
            count = sum(self.counts(edge).values())
            if edge == previous or edge not in allowed or (spec.target and spec.target != edge):
                rejected[edge] = "fora dos destinos autorizados para esta decisão"
            elif process["state"] != "up" or delivery["state"] != "up":
                rejected[edge] = f"processo={process['state']}, entrega={delivery['state']}"
            elif self.class_path_down(edge, kind, now):
                rejected[edge] = "falhas consecutivas no caminho da classe"
            elif count >= self.settings.capacity:
                rejected[edge] = "capacidade de sessões esgotada"
            else:
                candidates[edge] = {"sessions": count, **self.observers(edge, kind, now)}
        self.ordinal += 1
        decision = {
            "decision_id": uuid4().hex, "session_id": sid, "run_id": spec.run_id,
            "ordinal": self.ordinal, "seed": spec.seed, "timestamp_utc": utc(),
            "algorithm_version": self.settings.schema_version, "client_class": kind, "policy": spec.policy,
            "media_id": spec.media_id, "version": spec.version, "profile": spec.profile,
            "raw": candidates, "rejected": rejected, "previous_edge": previous,
            "references": {"latency_ms": self.settings.latency_reference_ms,
                           "throughput_bps": self.settings.throughput_reference_bps,
                           "sessions": self.settings.capacity},
            "weights_configured": self.settings.weights, "window_s": self.settings.window_s,
        }
        if not candidates:
            self.decisions.append({**decision, "reason": "Nenhum Edge elegível", "edge_id": None})
            raise Unavailable("Nenhum Edge elegível. Origin direto permanece manual.")
        edge, record = pick(spec.policy, candidates, self.settings, self.cursor, spec.seed, self.ordinal)
        if spec.policy not in ("manual", "random"):
            self.cursor = (list(NODES).index(edge) + 1) % len(NODES)
        decision.update(record, edge_id=edge)
        self.decisions.append(decision)
        return edge, decision

    def failover(self, session, request, now):
        if request.decision_id != session.decision["decision_id"]:
            raise ValueError("Decisão anterior à atribuição atual.")
        if session.state in ("ended", "expired") or session.spec.policy == "manual" or session.moves:
            raise ValueError("Sessão sem reatribuição disponível.")
        process, delivery = self.node_health(session.edge, now)
        failures = self.logs[session.edge].delivery_failures
        failure = failures.get(request.failed_request_id)
        publication = session.manifest.rsplit("/", 1)[0] + "/"
        confirmed = bool(failure and time.time()-self.settings.window_s < failure[0] <= time.time()+1
                         and failure[1].startswith(publication))
        if (not confirmed and process["state"] != "down" and delivery["state"] != "down" and
                not self.class_path_down(session.edge, session.kind, now)):
            raise ValueError("Falha de entrega ainda não confirmada.")

        allowed = set(session.spec.allowed_edges) & set(request.allowed_edges)
        edge, decision = self.select(session.id, session.kind, session.spec, allowed, now, session.edge)
        session.edge, session.decision, session.touched = edge, decision, now
        session.moves += 1
        session.route_changed_at = now
        session.optimization_pairs.clear()
        session.state = "reserved"
        return self.route(session)

    def optimize(self, session, request, now):
        # Somente opt-in do player convencional. Não modifica decisões congeladas.
        if (session.kind != "browser" or not session.spec.continuous or
                session.spec.policy != "adaptive" or session.state in ("ended", "expired")):
            raise ValueError("Sessão sem reavaliação contínua.")
        # Uma resposta perdida não deve deixar o navegador preso à decisão antiga.
        if request.decision_id != session.decision["decision_id"]:
            return self.route(session)
        if session.state != "active" or session.optimizations >= 8:
            return self.route(session)
        pairs = session.optimization_pairs
        values = {sample.edge: sample.latency_ms for sample in request.samples if sample.ok}
        allowed = set(session.spec.allowed_edges) & set(request.allowed_edges)
        current = session.edge
        others = allowed - {current}
        if set(values) != set(NODES) or current not in allowed or len(others) != 1:
            pairs.clear()
            return self.route(session)
        other = next(iter(others))
        if pairs and now - pairs[-1][0] < 2:
            return self.route(session)
        if pairs and now - pairs[-1][0] > 12:
            pairs.clear()
        pairs.append((now, values))
        if len(pairs) < 2 or now - session.route_changed_at < 15:
            return self.route(session)
        process, delivery = self.node_health(other, now)
        current_process, current_delivery = self.node_health(current, now)
        if (process["state"] != "up" or delivery["state"] != "up" or
                current_process["state"] != "up" or current_delivery["state"] != "up" or
                self.class_path_down(other, session.kind, now) or
                self.class_path_down(current, session.kind, now)):
            return self.route(session)
        loads = {edge: sum(self.counts(edge).values()) for edge in NODES}
        if loads[other] >= self.settings.capacity:
            return self.route(session)
        # Histerese: a vantagem deve aparecer nas DUAS rodadas, sem depender de uma sonda isolada.
        latency_wins = all(v[current] - v[other] >= max(40, .20 * v[current]) for _, v in pairs)
        # Não trocar por carga se o novo caminho for claramente mais lento.
        load_wins = (loads[current] - loads[other] >= 3 and
                     all(v[other] <= v[current] + 15 for _, v in pairs))
        if latency_wins:
            criterion = "least-latency"
            reason = "Reatribuição adaptativa · menor latência sustentada"
        elif load_wins:
            criterion = "least-load"
            reason = "Reatribuição adaptativa · menor carga de sessões"
        else:
            return self.route(session)
        evidence = {edge: [round(v[edge], 2) for _, v in pairs] for edge in NODES}
        edge, decision = self.select(session.id, session.kind, session.spec, {other}, now, current)
        decision.update(reason=reason, optimization={"criterion": criterion,
            "latency_samples_ms": evidence, "session_counts": loads, "cooldown_s": 15,
            "minimum_gain_ms": 40, "minimum_gain_fraction": .20})
        session.edge, session.decision, session.touched = edge, decision, now
        session.route_changed_at = now
        session.optimizations += 1
        pairs.clear()
        session.state = "reserved"
        return self.route(session)

    def route(self, session):
        edge, decision = session.edge, session.decision
        return {
            "session_id": session.id, "decision_id": decision["decision_id"], "edge_id": edge,
            "base_url": NODES[edge]["internal" if session.kind == "generator" else "browser"],
            "manifest_path": session.manifest, "policy": session.spec.policy, "reason": decision["reason"],
            "decision_utc": decision["timestamp_utc"], "previous_edge": decision["previous_edge"],
            "state": session.state, "opened_utc": session.opened_utc, "heartbeat_s": self.settings.heartbeat_s,
        }

    def observe(self, kind, data, now):
        for probe in data.samples:
            samples = self.probes[kind, probe.edge]
            if not samples or now - samples[-1][0] >= self.settings.interval_s * .8:
                samples.append((now, probe.ok, probe.latency_ms))

    def record(self, session, data, now):
        if session.state in ("ended", "expired"):
            raise ValueError("Sessão encerrada.")
        queue = session.metric_times
        while queue and now - queue[0][0] >= 1:
            queue.popleft()
        if sum(count for _, count in queue) + len(data.samples) > 48:
            raise Unavailable("Limite de telemetria por sessão.")
        if any(sample.decision_id != session.decision["decision_id"] for sample in data.samples):
            raise ValueError("Telemetria de atribuição antiga.")
        queue.append((now, len(data.samples)))
        for sample in data.samples:
            if sample.request_id and sample.request_id in session.request_ids:
                continue
            if len(session.request_ids) >= 4096:
                raise Unavailable("Limite de identificadores por sessão.")
            if sample.request_id:
                session.request_ids.add(sample.request_id)
            self.transfers[session.kind, session.edge].append((now, sample))

    def dashboard(self, now):
        items = []
        for key, edge in self.edges.items():
            process, delivery = self.node_health(key, now)
            counts = self.counts(key)
            counters = None
            if edge.counters_at is not None and now - edge.counters_at <= self.settings.window_s:
                counters = dict(zip(("active", "requests", "reading", "writing", "waiting"), edge.counters))
                counters.update(rps=edge.rps, age_s=now-edge.counters_at, resets=edge.resets)
            items.append({
                "edge_id": key, "process": process, "delivery": delivery,
                "nginx": counters, "sessions": {state: counts.get(state, 0) for state in
                                                ("reserved", "starting", "active", "paused")},
                "media": self.logs[key].snapshot(time.time(), self.settings.window_s),
                "browser": self.observers(key, "browser", now),
                "generator": self.observers(key, "generator", now),
                "cpu_percent": None, "memory_bytes": None,
            })
        return {"timestamp_utc": utc(), "settings": self.settings.model_dump(), "edges": items,
                "decisions": list(self.decisions)[-32:], "catalogue_age_s":
                None if self.catalogue_at is None else now - self.catalogue_at}


def utc():
    return datetime.now(timezone.utc).isoformat()


def sample_median(values):
    present = [value for value in values if value is not None]
    return median(present) if present else None
