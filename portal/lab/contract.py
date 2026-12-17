"""Contrato JSON compartilhado pelo portal e pela CLI, apenas com a stdlib."""
from copy import deepcopy
import json
import math
import os
from pathlib import Path
import re
import time
from uuid import uuid4

from .netem_profile import validate_profile

ID = re.compile(r"[a-f0-9]{24}")
GROUP = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")
TERMINAL = {"completed", "failed", "cancelled"}
DESTS = {"origin", "edge-01", "edge-02", "automatic"}
MAX_JSON = 48 * 1024
BROWSER_START_MARGIN_S = 5
BROWSER_REQUEST_LIMIT = 128
BROWSER_SESSION_ID = re.compile(r"[a-f0-9-]{32,36}")
BROWSER_UTC = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z")
WAN_WARM_LIMITS = {"clients": 8, "connections": 4, "rps": 10}
PLAYER_WARM_MIB, PLAYER_WARM_SECONDS, PLAYER_BUFFER_MARGIN_S = 32, 120, 12


def need(condition, message):
    if not condition:
        raise ValueError(message)


def shape(obj, allowed, required=()):
    need(isinstance(obj, dict) and not obj.keys() - set(allowed) and set(required) <= obj.keys(),
         "Campos ausentes ou fora do contrato.")
    return obj


def number(value, low, high, integer=False):
    need(type(value) in ((int,) if integer else (int, float)) and low <= value <= high and math.isfinite(value),
         f"Valor fora dos limites [{low}, {high}].")
    return value


def network_plan(plan, version, duration):
    need(isinstance(plan, list) and len(plan) <= 12, "Use até 12 eventos de rede.")
    if version == 1 and plan:
        raise ValueError("O network_plan legado era declarativo. Reescreva no schema 2 com perfis NetEm v1.")
    end = 0
    for item in plan:
        p = validate_profile(item).values
        need(p["offset_s"] >= end, "Ordene os eventos de rede sem sobreposição nominal.")
        end = p["offset_s"] + p["duration_s"]
        need(end <= duration, "O evento de rede ultrapassa a janela declarada de demanda.")


def supports_network(plan, capabilities):
    if not plan:
        return
    need(capabilities.get("available") and capabilities.get("baseline_verified"),
         "Emulação indisponível. Inicie o Executor com serve --netem.")
    need(capabilities.get("seed_supported") or all(p["seed"] is None for p in plan),
         "O tc deste ambiente não aceita seed.")



def scenario(raw):
    raw = deepcopy(raw)
    shape(raw, ("schema_version", "environment", "condition", "mode", "repetitions", "browser",
                "network_plan", "load", "baseline_id", "browser_plan", "prepare_only", "prepared_id", "object_demo", "w2"),
          ("schema_version", "environment", "condition", "mode", "load"))
    need(type(raw["schema_version"]) is int and raw["schema_version"] in (1, 2) and raw["environment"] in {"local", "wan"},
         "Ambiente ou schema desconhecido.")
    condition, mode = raw["condition"], raw["mode"]
    need(condition in ("A", "B", "C", "D", "R") and mode in ("scientific", "exploratory"),
         "Condição ou modo desconhecido.")
    repetitions = number(raw.setdefault("repetitions", 1), 1, 3, integer=True)
    browser = raw.setdefault("browser", False)
    need(type(browser) is bool, "O campo browser deve ser booleano.")
    need(mode != "scientific" or not browser, "Este protocolo científico reserva a demanda ao gerador.")
    sample = raw.get("object_demo")
    if sample is not None:
        shape(sample, ("media_id", "version", "profile", "edge"), ("media_id", "version", "profile", "edge"))
        need(raw["schema_version"] == 2 and mode == "exploratory" and not browser and condition != "R",
             "A demonstração por objeto exige uma rodada exploratória A, B, C ou D.")
        need(all(isinstance(sample[k], str) and re.fullmatch(r"[a-f0-9]{32}", sample[k])
                 for k in ("media_id", "version")), "Publicação inválida.")
        need(sample["profile"] in ("fixed","360p","480p","720p") and sample["edge"] in ("edge-01","edge-02"),
             "Representação ou Edge inválidos.")
    w2 = raw.get("w2")
    playback = raw.get("browser_plan")
    if w2 is not None:
        need(w2 in ("prepare", "A", "B", "C", "D", "E", "F", "G", "H", "I") and raw["environment"] == "wan"
             and playback is not None, "W2 exige o laboratório WAN e um plano de reprodução.")
    if playback is not None:
        shape(playback, ("media_id", "version", "edge", "quality", "play_seconds"),
              ("media_id", "version", "edge", "quality", "play_seconds"))
        need(browser and mode == "exploratory" and condition == "D" and raw["schema_version"] == 2,
             "O roteiro de player aquecido exige uma exploração D.")
        need(all(isinstance(playback[k], str) and re.fullmatch(r"[a-f0-9]{32}", playback[k])
                 for k in ("media_id", "version")), "Publicação do player inválida.")
        need(playback["edge"] in ("edge-01", "edge-02") and playback["quality"] in ("auto", "360p", "480p", "720p"),
             "Edge ou representação do player inválidos.")
        number(playback["play_seconds"], 72 if w2 else 8, 120 if w2 in ("prepare", "H", "I") else 72 if w2 else 24, integer=True)
        if w2:
            need(playback["play_seconds"] in ((72,120) if w2 == "prepare" else (120,) if w2 in ("H","I") else (72,)),
                 "Duração W2 incompatível com a condição.")
    need(mode != "exploratory" or (repetitions == 1 and (condition != "D" or playback is not None or sample is not None)),
         "Exploração usa uma rodada A, B ou C. O aquecimento integral exige destinos congelados.")
    need(isinstance(raw.setdefault("network_plan", []), list), "network_plan deve ser uma lista.")
    prepare_only, prepared_id = raw.get("prepare_only", False), raw.get("prepared_id")
    need(type(prepare_only) is bool, "Preparação inválida.")
    if prepare_only or prepared_id is not None:
        need(playback is not None and not raw.get("baseline_id"), "O recorte preparado pertence ao experimento de vídeo.")
        if prepare_only:
            need(prepared_id is None and not raw["network_plan"], "A preparação do cache ocorre em baseline.")
        else:
            need(isinstance(prepared_id, str) and ID.fullmatch(prepared_id), "Identificador do recorte preparado inválido.")
    if condition == "R":
        need(mode == "scientific" and repetitions == 1 and not raw.get("baseline_id"),
             "R usa uma rodada científica, sem baseline A ou navegador.")
    if raw.get("baseline_id") is not None:
        need(isinstance(raw["baseline_id"], str) and ID.fullmatch(raw["baseline_id"]),
             "Identificador de baseline inválido.")
    load = shape(raw["load"], ("schema_version", "name", "seed", "mode", "groups", "global_limits",
                              "destinations", "retries", "timeout_s", "retry_delay_s"),
                 ("schema_version", "name", "seed", "groups", "global_limits"))
    need(isinstance(load["name"], str) and GROUP.fullmatch(load["name"]), "Nome de cenário fora do contrato.")
    load["mode"] = "frozen" if mode == "scientific" else "exploratory"
    number(load["seed"], 0, 2**53-1, integer=True)
    caps = shape(load["global_limits"], ("clients", "connections", "rps", "mib", "duration_s"),
                 ("clients", "connections", "rps", "mib", "duration_s"))
    for field, hi in (("clients", 20), ("connections", 12), ("mib", 128), ("rps", 80)):
        number(caps[field], 1, hi, integer=field != "rps")
    number(caps["duration_s"], 1, 180)
    network_plan(raw["network_plan"], raw["schema_version"], caps["duration_s"])
    if playback is not None:
        need(caps["duration_s"] >= playback["play_seconds"] + 8 and not load["groups"] and all(
            item["link"] == "client-" + playback["edge"] for item in raw["network_plan"]),
            "Reserve tempo para abrir o player, sem gerador, e use o enlace Cliente–Edge da sessão.")
    if w2:
        rate = raw["network_plan"]
        limited = w2 in ("B", "C", "D", "F")
        need((w2 == "prepare") == prepare_only and (prepare_only or prepared_id is not None)
             and (playback["quality"] == "720p" if w2 in ("E", "F", "I") else playback["quality"] == "auto")
             and len(rate) == (4 if w2 in ("G", "H", "I") else int(limited)), "Condição W2 incompatível com o recorte ou tratamento.")
        if w2 in ("G", "H", "I"):
            # Mesma agenda ancorada em playing; H/I prolongam apenas a recuperação.
            expected_name = {"G":"abr-dynamic-g2", "H":"abr-dynamic-h", "I":"abr-dynamic-i"}[w2]
            need(caps["duration_s"] == (140 if w2 == "G" else 180) and load["name"] == expected_name and not load["groups"] and caps["clients"] == caps["connections"] == 1
                 and [(p["offset_s"], p["duration_s"], p["rate_mbps"]) for p in rate] ==
                     [(0, 20, 8), (20, 20, 1.0), (40, 14, 2.2), (54, 18 if w2 == "G" else 66, 8)]
                 and all(p["direction"] == "reverse" and p["link"] == "client-" + playback["edge"]
                         and p["queue_packets"] == 1000 and not (p["delay_ms"] or p["jitter_ms"] or p["loss_pct"])
                         for p in rate), "G/H/I exigem a sequência fixa de taxas no mesmo enlace de saída.")
        if limited:
            p = rate[0]
            need(p["direction"] == "reverse" and p["rate_mbps"] is not None and p["offset_s"] == 0
                 and p["duration_s"] == caps["duration_s"] and not (p["delay_ms"] or p["jitter_ms"] or p["loss_pct"]),
                 "W2 usa taxa estática na saída compartilhada durante toda a demanda.")
    if condition == "R" and raw["network_plan"]:
        plan = raw["network_plan"]
        p = plan[0]
        need(len(plan) == 1 and p["link"] in {"client-edge-01", "client-edge-02"} and p["offset_s"] == 0
             and p["duration_s"] >= caps["duration_s"] - 5 and p["delay_ms"] > 0
             and p["direction"] == "both" and not (p["rate_mbps"] or p["jitter_ms"] or p["loss_pct"]),
             "R só aceita atraso estático bidirecional em um enlace de acesso.")
    retries = number(load.get("retries", 0), 0, 2, integer=True)
    groups = load["groups"]
    if sample is not None:
        need(not groups and not raw["network_plan"] and retries == 0 and caps["connections"] == 1 and caps["clients"] == 1,
             "O teste por objeto usa uma conexão, sem carga concorrente nem emulação.")
    need(isinstance(groups, list) and len(groups) <= 10 and (groups or browser or sample is not None), "Quantidade de grupos inválida.")
    clients, objects = 0, 0
    for group in groups:
        validate_group(group)
        count = group["clients"]
        clients += count
        objects += count * group.get("max_requests", 25)
        if mode == "scientific" and condition != "R":
            need(group["destination"] != "automatic", "A matriz A/B/C/D exige rotas fixas por grupo.")
    need(clients <= caps["clients"], "Quantidade de clientes supera a cota do cenário.")
    if raw["environment"] == "wan":
        ceilings = ({"clients": 2, "connections": 2, "rps": 10} if w2 in ("C", "D") else
                    WAN_WARM_LIMITS if mode == "scientific" and condition in ("D", "R") else dict.fromkeys(WAN_WARM_LIMITS, 1))
        need(raw["schema_version"] == 2 and all(caps[key] <= limit for key, limit in ceilings.items())
             and not retries and repetitions == 1 and (not browser or not groups)
             and all(not group.get("loop") and group["workload"] != "saturation" for group in groups)
             and not load.get("destinations"),
             "WAN usa uma rodada sem saturação, loop, retries ou limites por destino. "
             "Vários clientes só em D/R científicos com cache verificado.")

    # A preserva a demanda e usa a origem. B/C/D mantêm a mesma distribuição pelos Edges.
    if mode == "scientific" and condition == "A":
        for group in groups:
            group["destination"] = "origin"
    if mode == "scientific" and condition in ("B", "C", "D"):
        need(all(group["destination"] in {"edge-01", "edge-02"} for group in groups),
             "B, C e D exigem rotas fixas nos Edges.")
    if condition == "R":
        auto = [group for group in groups if group["destination"] == "automatic"]
        need(len(auto) == 1 and (raw["environment"] == "wan" or len(groups) > 1)
             and all(group["destination"] != "origin" for group in groups),
             "R exige um grupo automático e carga dirigida aos Edges.")
    rounds = repetitions
    byte_cap = caps["mib"] * rounds * 1024**2
    need(byte_cap <= 384 * 1024**2, "Orçamento total da campanha excedido.")
    if w2 in ("C", "D"):
        need(caps["clients"] == caps["connections"] == 2, "W2 usa exatamente dois consumidores e duas conexões virtuais.")
        objects = 160
    if sample is not None:
        objects = 2
    demand_bound = 60 * 80 if mode == "exploratory" and groups and raw["environment"] == "local" else objects
    warm_mib, warm_seconds = (PLAYER_WARM_MIB, PLAYER_WARM_SECONDS) if playback else (64, 45)
    budget = {"clients": caps["clients"], "initial_clients": clients, "connections": caps["connections"],
              "request_attempts": rounds*demand_bound*(retries+1), "bytes": byte_cap,
              "warm_margin_s": PLAYER_BUFFER_MARGIN_S if playback else 0,
              "warm_bytes_cap": warm_mib * 1024**2 * rounds if condition in ("D", "R") else 0,
              "demand_seconds": rounds*caps["duration_s"], "warm_seconds_cap": warm_seconds*rounds if condition in ("D", "R") else 0,
              "repetitions": rounds}
    need(len(json.dumps(raw).encode()) <= MAX_JSON, "Cenário longo demais.")
    return raw, budget


def validate_group(group):
    shape(group, ("id", "clients", "destination", "workload", "assets", "policy", "pacing", "arrival",
                  "offset_s", "spread_s", "duration_s", "prefetch_s", "interval_s", "popularity",
                  "zipf_alpha", "loop", "max_requests"),
          ("id", "clients", "destination", "workload", "assets"))
    need(isinstance(group["id"], str) and GROUP.fullmatch(group["id"]), "ID de grupo inválido.")
    need(group["destination"] in DESTS, "Destino não autorizado.")
    number(group["clients"], 1, 20, integer=True)
    number(group.get("max_requests", 25), 3, 80, integer=True)
    need(isinstance(group["assets"], list) and 1 <= len(group["assets"]) <= 8, "Selecione os objetos do grupo.")
    for asset in group["assets"]:
        shape(asset, ("media_id", "version", "profile"), ("media_id", "version", "profile"))
        need(all(isinstance(asset[key], str) and re.fullmatch(r"[a-f0-9]{32}", asset[key])
                 for key in ("media_id", "version")), "Mídia ou versão inválida.")
        need(asset["profile"] in ("fixed", "360p", "480p", "720p"), "Qualidade fora do contrato.")


def write_json(path, obj):
    tmp = path.with_name(f".{uuid4().hex}.tmp")
    with tmp.open("x", encoding="utf-8") as file:
        json.dump(obj, file, ensure_ascii=False, allow_nan=False)
        file.write("\n")
        file.flush()
        os.fsync(file.fileno())
    tmp.replace(path)


def read_json(path, default=None):
    try:
        return json.loads(path.read_bytes())
    except FileNotFoundError:
        return default


def command(raw):
    shape(raw, ("op", "run_id", "scenario", "group", "count", "payload"), ("op",))
    op = raw["op"]
    if op == "submit":
        shape(raw, ("op", "scenario"), ("op", "scenario"))
        raw = {"op": op, "scenario": scenario(raw["scenario"])[0]}
    elif op in ("quick-network", "quick-reset", "quick-release", "quick-clients"):
        shape(raw, ("op", "payload"), ("op", "payload"))
        data = raw["payload"]
        if op == "quick-clients":
            fields = ("count", "destination", "policy", "asset")
            shape(data, fields, fields)
            number(data["count"], 0, 8, integer=True)
            need(data["destination"] in ("automatic", "edge-01", "edge-02", "origin"), "Destino rápido inválido.")
            need(data["policy"] in ("adaptive", "least-latency", "least-load", "round-robin", "random"), "Política rápida inválida.")
            validate_group({"id":"quick", "clients":1, "destination":data["destination"],
                            "workload":"paced", "assets":[data["asset"]]})
        else:
            fields = ("tool", "session", "profile")
            shape(data, fields, ("tool", "session"))
            need(data["tool"] in ("abr", "band", "lat", "jit", "loss", "routing", "clients", "all"), "Ferramenta rápida inválida.")
            need(data["session"] is None or isinstance(data["session"], str) and
                 re.fullmatch(r"[a-f0-9-]{32,36}", data["session"]), "Sessão rápida inválida.")
            if op == "quick-network":
                need(data["tool"] not in ("clients", "all"), "Ferramenta sem perfil de rede.")
                profile = validate_profile(data.get("profile"))
                need(profile.shaped and profile.values["duration_s"] == 180 and profile.values["offset_s"] == 0,
                     "Perfil rápido fora da janela local.")
            else:
                need("profile" not in data, "Restauração rápida não recebe perfil.")
    elif op == "wan-open":
        shape(raw, ("op", "payload"))
        if "payload" in raw:
            fields = ("attempts", "mib", "seconds")
            budget = shape(raw["payload"], fields, fields)
            for value in budget.values():
                number(value, 1, 10000, integer=True)
    else:
        need(isinstance(raw.get("run_id"), str) and ID.fullmatch(raw["run_id"]), "ID de execução inválido.")
        if op == "cancel":
            shape(raw, ("op", "run_id"))
        elif op in ("add", "resize", "stop"):
            need(isinstance(raw.get("group"), str) and GROUP.fullmatch(raw["group"]), "Grupo inválido.")
            if op == "add":
                shape(raw, ("op", "run_id", "group", "payload"), ("payload",))
                validate_group(raw["payload"])
                need(raw["payload"]["id"] == raw["group"], "IDs de grupo divergentes.")
            elif op == "resize":
                shape(raw, ("op", "run_id", "group", "count"), ("count",))
                number(raw["count"], 0, 20, integer=True)
            else:
                shape(raw, ("op", "run_id", "group"))
        elif op in ("network-apply", "network-reset"):
            if op == "network-apply":
                shape(raw, ("op", "run_id", "payload"), ("payload",))
                profile = validate_profile(raw["payload"]).values
                need(profile["offset_s"] == 0, "Intervenção manual usa offset zero.")
            else:
                shape(raw, ("op", "run_id"))
        elif op in ("browser-start", "browser-playing"):
            shape(raw, ("op", "run_id", "payload"), ("op", "run_id", "payload"))
            keys = ("session_id", "playing_utc") if op == "browser-playing" else ("session_id",)
            data = shape(raw["payload"], keys, keys)
            if op == "browser-playing":
                stamp = data["playing_utc"]
                need(isinstance(stamp, str) and BROWSER_UTC.fullmatch(stamp), "Relógio de playing inválido.")
            need(isinstance(data["session_id"], str) and BROWSER_SESSION_ID.fullmatch(data["session_id"]),
                 "Sessão de navegador inválida.")
        elif op == "browser":
            shape(raw, ("op", "run_id", "payload"), ("payload",))
            data = shape(raw["payload"], ("session_id", "source_id", "run_id", "metrics", "started_utc", "series", "stalls",
                                      "media_id", "media_version", "requested_quality", "terminal_status", "requests", "eligible_requests", "browser_cache_requests", "ended_utc"),
                         ("session_id", "metrics"))
            need(isinstance(data["session_id"], str) and re.fullmatch(r"[a-f0-9-]{32,36}", data["session_id"]),
                 "Sessão de navegador inválida.")
            metrics = shape(data["metrics"], ("startup_ms", "stall_count", "stall_seconds", "active_seconds",
                                               "rebuffering_ratio_percent", "bytes_received", "cache_statistics",
                                               "first_frame_ms", "avg_played_bitrate_bps", "played_quality", "abr_estimate_bps",
                                               "quality_switches", "last_segment_throughput_bps", "effective_resolution"))
            need(len(json.dumps(metrics).encode()) <= 3072, "Telemetria do navegador longa demais.")
            if metrics.get("active_seconds") is not None:
                number(metrics["active_seconds"], 0, 240)
            if "terminal_status" in data:
                need(data["terminal_status"] in ("ended", "stopped", "error", "autoplay-blocked"), "Estado do player inválido.")
            if "started_utc" in data:
                stamp = data["started_utc"]
                need(isinstance(stamp, str) and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z", stamp),
                     "Relógio de navegador inválido.")
            for count in ("eligible_requests", "browser_cache_requests"):
                if count in data:
                    number(data[count], 0, 2500, integer=True)
            if "ended_utc" in data:
                stamp = data["ended_utc"]
                need(isinstance(stamp, str) and BROWSER_UTC.fullmatch(stamp), "Fim da sessão inválido.")
            requests = data.get("requests", [])
            need(isinstance(requests, list) and len(requests) <= BROWSER_REQUEST_LIMIT,
                 "Requisições do navegador fora do orçamento.")
            for entry in requests:
                need(isinstance(entry, list) and len(entry) == 7, "Requisição do navegador inválida.")
                rid, path, status, size, stamp, elapsed, transport = entry
                need(isinstance(rid, str) and re.fullmatch(r"[a-f0-9]{32}", rid)
                     and isinstance(path, str) and len(path) <= 144 and path.startswith("/videos/")
                     and isinstance(stamp, str) and BROWSER_UTC.fullmatch(stamp)
                     and transport in ("network", "unconfirmed"),
                     "Correlação do navegador inválida.")
                number(status, 200, 299, integer=True)
                number(size, 0, 16 * 1024**2, integer=True)
                number(elapsed, 0, 240000)
            for field, limit, width in (("series", 128, 6), ("stalls", 48, 2)):
                rows = data.get(field, [])
                need(isinstance(rows, list) and len(rows) <= limit, "Série de QoE fora do orçamento.")
                for row in rows:
                    need(isinstance(row, list) and len(row) == width, "Amostra de QoE inválida.")
                    number(row[0], 0, 240000)
                    for value in row[1:width if field == "stalls" else width-1]:
                        if value is not None:
                            number(value, 0, 1_000_000_000_000)
                    if field == "series":
                        need(row[-1] in (None, "fixed", "360p", "480p", "720p"), "Representação desconhecida.")
        else:
            raise ValueError("Operação fora da lista permitida.")
    return raw


def send(inbox, raw):
    raw = command(raw)
    need(sum(1 for _ in inbox.glob("*.json")) < 64, "Fila de controle cheia.")
    receipt = uuid4().hex[:24]
    write_json(inbox / (receipt + ".json"), raw)
    return receipt


def heartbeat_fresh(root):
    state = read_json(root / "platform.json", {})
    return state.get("online") and 0 <= time.time() - state.get("heartbeat", 0) < 8
