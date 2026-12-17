"""Preparação persistente e intervenção local para o protocolo WAN W2."""
from datetime import datetime
from hashlib import sha256
import time
import re

from experiment_docker import PORTS, http_get
from experiment_records import ndjson, utc
from lab.contract import PLAYER_BUFFER_MARGIN_S, read_json, write_json
from lab.netem_profile import IPS, Profile
from loadgen.hls import master, segments
from wan_gateway import INTERVAL, MARGIN, MAX_BODY, MIB

RETAINED_BYTES = 56 * MIB  # Folga para metadados na zona Nginx de 64 MiB.
VARIANTS = {"360p", "480p", "720p"}

def retained_bytes(plan):
    return 112 * MIB if plan["play_seconds"] == 120 else RETAINED_BYTES


class Preparation:
    def __init__(self, runner, job, directory, recipe):
        self.runner, self.job, self.directory, self.recipe = runner, job, directory, recipe
        self.plan = job.spec["browser_plan"]
        self.root = f'/videos/{self.plan["media_id"]}/{self.plan["version"]}/'
        self.port = PORTS[self.plan["edge"]]
        self.rows = recipe["objects"]
        self.present = set()
        self.missing = set()  # HTTP 412 sob o selo, não um HIT divergente.
        self.manifests = {}
        self.planned = recipe.get("planned")
        self.verified = 0

    def persist(self, stage):
        self.recipe["planned"] = self.planned
        self.recipe["present"] = len(self.present)
        self.recipe["bytes"] = sum(self.rows[path]["bytes"] for path in self.present)
        write_json(self.runner.w2_file, self.recipe)
        write_json(self.directory / "preparation.json", self.recipe)
        self.job.update(preparation={"stage": stage, "planned": self.planned,
                                    "prepared": len(self.present), "verified": self.verified,
                                    "bytes": self.recipe["bytes"], "windows": len(self.recipe["windows"])})

    def prior_sealed_miss(self, path):
        # Consultar somente rodadas da mesma preparação, nunca outros recortes.
        for window in reversed(self.recipe["windows"][:-1]):
            run_id = window.get("run_id", "")
            if not re.fullmatch(r"[a-f0-9]{24}", run_id):
                continue
            part = self.runner.public / "runs" / run_id / "r1"
            previous = read_json(part / "preparation.json", {})
            if (previous.get("zone") != self.recipe["zone"] or
                    previous.get("plan") != self.recipe["plan"]):
                continue
            for row in ndjson(part / "edges.jsonl"):
                if (row.get("uri") == path and row.get("edge_id") == self.plan["edge"]
                        and row.get("method") == "GET" and row.get("status") == 412
                        and row.get("cache_status") == "MISS"):
                    return {"run_id": run_id, "request_id": row.get("request_id")}
        return None

    def request(self, path, *, playlist=False, local=False):
        self.job.check()
        old = self.rows.get(path)
        limit = 64 * 1024 if playlist else MAX_BODY
        # http_get lê blocos: EOF prematuro pode não levantar IncompleteRead.
        # Não usar o tamanho antigo como limite de uma recuperação de MISS.
        for attempt in range(1 if local else 3):
            if not local:
                window = self.runner.wan_status()
                if (not window["open"] or window["seconds_left"] < INTERVAL + 5 or
                        window["byte_limit"] - window["bytes"] <= MARGIN):
                    return False
            status, headers, body, size = http_get(self.port, path,
                request_headers=self.runner.player_cache_headers(), limit=limit,
                timeout=18, cancel=self.job.check)
            cache = headers.get("x-cache-status")
            if status == 412 and local:
                self.missing.add(path)
                return False
            if status == 429 and not local:
                return False
            if status != 200 or cache not in (("HIT",) if local else ("MISS", "HIT", "EXPIRED", "REVALIDATED")) or not size:
                raise RuntimeError(f"Preparo W2 falhou em {path.rsplit('/', 1)[-1]}: HTTP {status}, cache {cache}.")
            declared = headers.get("content-length", "")
            if declared.isdecimal() and int(declared) == size == len(body):
                break
            self.job.log("w2_incomplete_body", path=path, received=size, declared=declared,
                         local=local, attempt=attempt+1)
            if local:
                raise RuntimeError("HIT com corpo incompleto; preparação não certificada.")
        else:
            # Sem registrar o corpo incompleto; permite retomar na próxima janela.
            return False
        checksum = sha256(body).hexdigest()
        replacement = None
        if old and (size, checksum) != (old["bytes"], old["sha256"]):
            # Um GET anterior pode ter preenchido o cache antes de falhar na
            # comparação com o registro truncado. Permitir o HIT completo
            # apenas com MISS 412 histórico e prova criptográfica do prefixo.
            proof = self.prior_sealed_miss(path) if local and self.plan["play_seconds"] == 120 else None
            prefix_ok = 0 < old["bytes"] < size and sha256(body[:old["bytes"]]).hexdigest() == old["sha256"]
            permitted = bool(proof) if local else path in self.missing
            if self.plan["play_seconds"] != 120 or not permitted or not prefix_ok:
                self.job.log("w2_integrity_mismatch", path=path, local=local, cache=cache,
                             old_bytes=old["bytes"], new_bytes=size, prefix_ok=prefix_ok,
                             prior_miss=proof, current_miss=path in self.missing)
                raise RuntimeError(f"Integridade W2: {path.rsplit('/', 2)[-2:]}, antigo {old['bytes']} B, atual {size} B, prefixo={prefix_ok}, local={local}, prova_MISS={permitted}.")
            replacement = {"path": path, "previous": dict(old), "new_bytes": size,
                           "new_sha256": checksum, "new_request_id": headers.get("x-request-id"),
                           "reason": "sealed_hit_after_prior_miss_exact_prefix" if local else "sealed_412_and_exact_prefix_of_complete_body",
                           "prior_miss": proof, "utc": utc()}
        if sum(row["bytes"] for row in self.rows.values()) - (old["bytes"] if old else 0) + size > retained_bytes(self.plan):
            raise RuntimeError(f"O corpus excede {retained_bytes(self.plan)//MIB} MiB de corpos na zona experimental. Selecione outra publicação.")
        if playlist:
            self.manifests[path] = body
        if not local or replacement is not None:
            event = {"path": path, "bytes": size, "sha256": checksum, "phase": "warm", "cache": cache,
                     "edge": self.plan["edge"], "request_id": headers.get("x-request-id")}
            if replacement is not None:
                self.recipe.setdefault("repairs", []).append(replacement)
                self.job.log("w2_truncated_record_repaired", **replacement)
            self.rows[path] = event
            if not local:
                self.recipe["windows"][-1]["gets"].append(event)
        self.present.add(path)
        if not local or replacement is not None:
            self.persist("revalidate" if local else "segments")
        elif len(self.present) % 8 == 0:
            self.job.update(preparation={"stage":"revalidate", "planned":self.recipe.get("planned"),
                "prepared":len(self.present), "verified":len(self.present), "bytes":self.recipe.get("bytes",0),
                "windows":len(self.recipe["windows"])})
        return True

    def paths(self):
        main = self.root + "master.m3u8"
        yield main
        variants = master(self.manifests[main])
        if set(variants) != VARIANTS:
            raise ValueError("A W2 exige as representações 360p, 480p e 720p.")
        playlists = [self.root + variant for variant in variants.values()]
        yield from playlists
        queue = []
        target = self.plan["play_seconds"] + PLAYER_BUFFER_MARGIN_S
        for playlist in playlists:
            elapsed = 0
            for filename, duration in segments(self.manifests[playlist]):
                if elapsed >= target:
                    break
                queue.append(playlist.rsplit("/", 1)[0] + "/" + filename)
                elapsed += duration
            if elapsed < target:
                raise ValueError(f"A representação precisa cobrir {target} s, incluindo a margem de buffer.")
        self.planned = 1 + len(playlists) + len(queue)
        yield from queue

    def run(self):
        self.runner.seal_wan(self.job, self.directory)
        seal = self.runner.root / "wan/sealed.json"
        write_json(self.runner.w2_file, self.recipe)
        write_json(self.directory / "preparation.json", self.recipe)
        # Valida corpos já registrados sem permitir revalidação WAN.
        check_deadline = time.monotonic() + (90 if self.plan["play_seconds"] == 120 else 60)
        for path in list(self.rows):
            if time.monotonic() >= check_deadline:
                raise TimeoutError("A verificação do lote anterior excedeu o prazo.")
            self.request(path, playlist=path.endswith(".m3u8"), local=True)
        seal.unlink()
        for path in self.paths():
            if path not in self.present and not self.request(path, playlist=path.endswith(".m3u8")):
                break
        self.runner.seal_wan(self.job, self.directory)
        if self.planned is None or len(self.present) != self.planned:
            self.persist("awaiting_window")
            return False
        # O próprio GET selado comprova HIT e integridade, inclusive para Vary.
        local_rows = []
        verify_deadline = time.monotonic() + (90 if self.plan["play_seconds"] == 120 else 60)
        for path in sorted(self.present):
            if time.monotonic() >= verify_deadline:
                raise TimeoutError("A confirmação final dos HITs excedeu o prazo.")
            self.job.check()
            row = self.rows[path]
            code, headers, _, _ = http_get(self.port, path, method="HEAD", limit=0,
                request_headers=self.runner.player_cache_headers(), timeout=3, cancel=self.job.check)
            if code != 200 or headers.get("x-cache-status") != "HIT":
                raise RuntimeError("Um objeto perdeu o HIT antes de concluir a preparação.")
            self.verified += 1
            local_rows.append({**row, "phase": "warm-verify", "cache": "HIT", "bytes": 0,
                               "request_id": headers.get("x-request-id")})
            if self.verified % 8 == 0:
                self.job.update(preparation={"stage": "verify", "planned": self.planned,
                    "prepared": len(self.present), "verified": self.verified, "bytes": self.recipe["bytes"],
                    "windows":len(self.recipe["windows"])})
        write_json(self.directory / "warm.json", [*self.rows.values(), *local_rows])
        self.persist("verified")
        return True


class Demand:
    def __init__(self, runner, job, part, prepared):
        self.runner, self.job, self.part = runner, job, part
        self.condition = job.spec["w2"]
        self.playing = None
        self.playing_utc = None
        self.entered = self.removed = False
        self.engine = job.id + "-w2"
        self.engine_started = False
        self.events = []
        self.prepared = prepared

    def event(self, event, **fields):
        row = {"event": event, "utc": utc(), "monotonic_s": time.monotonic(), **fields}
        self.events.append(row)
        write_json(self.part / "w2.json", {"condition": self.condition, "events": self.events})
        self.job.log("w2_" + event, **fields)

    def record_playing(self, stamp):
        if self.playing is not None:
            return
        lag = (datetime.fromisoformat(utc()) - datetime.fromisoformat(stamp)).total_seconds()
        now = time.monotonic()
        epoch = self.job.state["demand_epoch"]["monotonic_s"]
        deadline = epoch + self.job.spec["load"]["global_limits"]["duration_s"]
        duration = self.job.spec["browser_plan"]["play_seconds"]
        if not -.1 <= lag <= 5 or not epoch <= now - lag <= deadline - duration:
            raise ValueError(f"O playing não pode ser alinhado a uma janela integral de {duration} s.")
        self.playing_utc = stamp
        self.playing = now - lag
        self.event("playing", browser_utc=stamp, event_monotonic_s=self.playing, delivery_s=lag,
                   session_id=self.job.browser_session)

    def queue(self):
        planned = self.job.spec["network_plan"]
        snapshot = self.runner.netem.verify()
        expected = planned[0] if planned else None
        if self.condition in ("G", "H", "I"):
            # abr-dynamic-g: NetworkRound é o único proprietário das filas.
            # No encerramento de uma tentativa incompleta, preserve o estado observado.
            expected = snapshot["profile"]
            if expected not in planned:
                raise RuntimeError("O estado das filas divergiu da agenda G.")
        elif snapshot["profile"] != expected:
            raise RuntimeError("O estado das filas divergiu do tratamento W2.")
        if expected:
            role = "edge1" if self.job.spec["browser_plan"]["edge"] == "edge-01" else "edge2"
            if Profile(expected).endpoints() != {role: [IPS["generator"], IPS["ingress"]]}:
                raise RuntimeError("Player e virtuais precisam compartilhar a classe 510:2 na saída do Edge.")
        return snapshot

    def start(self):
        snapshot = self.queue()
        if self.condition in ("G", "H", "I") and snapshot["profile"] != self.job.spec["network_plan"][0]:
            raise RuntimeError("G não iniciou na primeira taxa prevista.")
        self.event("armed", queue=snapshot, prepared_id=self.prepared["id"])
        if self.condition not in ("C", "D"):
            return
        self.engine_started = True
        self.job.update(active_engine=self.engine)
        self.runner.pipe.call("start", payload={"run_id": self.engine, "scenario": self.job.spec["load"],
                                              "sealed_origin": self.runner.player_cache_headers()["Origin"]})

    def step(self):
        if not self.runner.wan_status().get("sealed"):
            raise RuntimeError("A saída WAN deixou de estar selada.")
        if not self.engine_started:
            return
        status = self.runner.pipe.call("status", id=self.engine)
        self.job.update(live=status)
        if status["status"] not in ("preparing", "running"):
            raise RuntimeError("O gerador W2 terminou antes do encerramento da demanda.")
        if not self.playing:
            return
        elapsed = time.monotonic() - self.playing
        if not self.entered and elapsed >= 15:
            if elapsed > 20 or status["status"] != "running":
                raise RuntimeError("Janela de entrada dos consumidores W2 perdida.")
            plan = self.job.spec["browser_plan"]
            group = {"id":"w2", "clients":2, "destination":plan["edge"],
                     "assets":[{"media_id":plan["media_id"], "version":plan["version"], "profile":"360p"}],
                     "arrival":"simultaneous", "workload":"paced", "duration_s":62, "max_requests":80}
            self.event("entry_requested")
            status = self.runner.pipe.call("add", id=self.engine, group="w2", payload=group)
            self.entered = True
            self.event("entry_accepted", status=status.get("groups", {}).get("w2"), queue=self.queue())
        if self.condition == "D" and self.entered and not self.removed and elapsed >= 40:
            if elapsed > 45:
                raise RuntimeError("Janela de retirada dos consumidores W2 perdida.")
            self.event("withdrawal_requested")
            status = self.runner.pipe.call("stop", id=self.engine, group="w2")
            self.removed = True
            self.event("withdrawal_accepted", status=status.get("groups", {}).get("w2"), queue=self.queue())

    def finish(self):
        try:
            self.event("ended", queue=self.queue(), gateway=self.runner.wan_status())
        finally:
            self.stop_engine()
        write_json(self.part / "w2-controller-final.json", self.runner.controller_dashboard())

    def stop_engine(self):
        if self.engine_started:
            try:
                self.runner.pipe.call("cancel", id=self.engine)
            finally:
                self.runner.collect_engine(self.engine, self.part)
                self.job.update(active_engine=None)

    def assess(self, meter):
        """Codifica critérios instrumentais, sem avaliar o sentido dos efeitos de QoE."""
        reasons = []
        sessions = read_json(self.job.root / "browser.json", [])
        browser = sessions[0] if len(sessions) == 1 else {}
        reconciled = read_json(self.part / "browser-requests.json", [])
        matched = [row for row in reconciled if row["matched"]]
        eligible = browser.get("eligible_requests", 0)
        initial = self.job.state["wan_demand_start"]
        if not meter.get("sealed") or any(meter.get(k) != initial.get(k) for k in ("attempts", "bytes")):
            reasons.append("gateway alterado durante a demanda")
        if not browser or browser.get("terminal_status") == "stopped":
            reasons.append("sessão do navegador ausente ou interrompida")
        if browser.get("browser_cache_requests", 0) or any(row["cache_status"] != "HIT" for row in matched):
            reasons.append("a entrega do navegador divergiu do cache quente")
        if not eligible or len(matched) / eligible < .90:
            reasons.append("cobertura de atribuição inferior a 90%")
        if self.playing_utc is None or browser.get("terminal_status") != "ended":
            reasons.append("janela temporal incompleta, preservada como desfecho de reprodução")
        elif not browser.get("ended_utc") or self.offset(browser["ended_utc"]) < self.job.spec["browser_plan"]["play_seconds"] - .1:
            reasons.append("o navegador encerrou antes da janela prevista")
        if self.condition in ("C", "D") and self.playing_utc is not None:
            reasons.extend(self.assess_competition(matched))
        if self.condition in ("G", "H", "I"):
            timeline = read_json(self.part / "network.json", {})
            applied = timeline.get("applied", [])
            planned = self.job.spec["network_plan"]
            if (not timeline.get("complete") or not timeline.get("restored") or timeline.get("manual_override")
                    or [x.get("profile") for x in applied] != planned):
                reasons.append("agenda de quatro taxas não comprovada e restaurada")
            if self.condition in ("H", "I"):
                # Não confundir truncamento da instrumentação com resultado de QoE.
                if eligible > 128:
                    reasons.append("telemetria de requisições excedeu o limite de 128")
                if self.condition == "I" and any(row[-1] not in (None, "720p") for row in browser.get("series", [])):
                    reasons.append("representação observada divergiu do controle 720p")
            if self.playing is not None and len(applied) == 4:
                transitions = [x["confirmed"]["monotonic_s"] - self.playing for x in applied[1:]]
                # Requer exposição mínima a todas as fases, sem selecionar resultados pela qualidade.
                # G2: nominal offsets are relative to first playing. Record actual kernel confirmations.
                if (any(not target - .1 <= actual <= target + 5 for actual, target in zip(transitions, (20,40,54)))
                        or transitions[1]-transitions[0] < 15 or transitions[2]-transitions[1] < 9):
                    reasons.append("exposição temporal às quatro taxas fora do envelope G")
                self.event("abr_dynamic_phases", rates_mbps=[8,1,2.2,8], transitions_after_playing_s=transitions,
                           playing_offset_s=self.playing-timeline["demand_epoch"]["monotonic_s"])
        self.event("assessment", eligible_browser_requests=eligible, reconciled_browser_requests=len(matched),
                   playback_outcome=browser.get("terminal_status"), reached_playing=self.playing_utc is not None,
                   temporal_comparison_eligible=not reasons, reasons=reasons)
        return reasons

    def offset(self, stamp):
        return (datetime.fromisoformat(stamp) - datetime.fromisoformat(self.playing_utc)).total_seconds()

    def assess_competition(self, browser):
        reasons = []
        events = read_json(self.part / "events.json", [])
        requests = ndjson(self.part / "requests.jsonl")
        edges = {row["request_id"]: row for row in ndjson(self.part / "edges.jsonl")}
        source = self.runner.public / "runs" / self.prepared["id"] / "r1" / "warm.json"
        expected = {row["path"]:row["sha256"] for row in read_json(source, []) if row["phase"] == "warm"}
        entries = [row for row in events if row["action"] == "client_enter"]
        departures = [row for row in events if row["action"] == "client_leave"]
        edge = self.job.spec["browser_plan"]["edge"]
        if len(entries) != 2 or any(row["edge_id"] != edge or not 15 <= self.offset(row["timestamp_utc"]) <= 20
                                    for row in entries):
            reasons.append("entrada de dois virtuais no mesmo Edge fora do envelope")
        if self.condition == "D" and (len(departures) != 2 or any(
                not 40 <= self.offset(row["timestamp_utc"]) <= 45 for row in departures)):
            reasons.append("retirada dos dois virtuais fora do envelope")
        if self.condition == "C" and (len(departures) != 2 or any(
                self.offset(row["timestamp_utc"]) < 71.9 for row in departures)):
            reasons.append("os virtuais encerraram antes do fim da condição C")
        spans = {}
        for row in requests:
            if row.get("status") not in (200, None) or row.get("error") == "sealed-cache-unverified":
                reasons.append("a entrega dos virtuais divergiu do cache quente")
                break
            if row.get("status") != 200 or row.get("error"):
                continue
            observed = edges.get(row["request_id"], {})
            if (observed.get("edge_id") != edge or observed.get("uri") != row["path"] or
                    observed.get("body_bytes_sent") != row["bytes"] or observed.get("cache_status") != "HIT" or
                    expected.get(row["path"]) != row["sha256"]):
                reasons.append("um corpo dos virtuais não foi reconciliado com a preparação")
                break
            if row["phase"] == "demand" and row["kind"] == "segment":
                elapsed = observed["timestamp_utc_epoch"] - datetime.fromisoformat(self.playing_utc).timestamp()
                spans.setdefault(row["client_id"], []).append(elapsed)
        if len(spans) != 2:
            reasons.append("tráfego útil ausente em um dos virtuais")
        else:
            lower = max(min(times) for times in spans.values())
            upper = min(max(times) for times in spans.values())
            epoch = datetime.fromisoformat(self.playing_utc).timestamp()
            media = [row["edge_logged_epoch_s"] - epoch for row in browser if row["path"].endswith(".ts")]
            if upper - lower < 10 or sum(lower <= point <= upper for point in media) < 2:
                reasons.append("sobreposição inferior ao mínimo de tráfego útil")
        return reasons
