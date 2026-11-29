"""Contrato JSON compartilhado pelo portal e pela CLI, apenas com a stdlib."""
from copy import deepcopy
import json
import math
import os
from pathlib import Path
import re
import time
from uuid import uuid4

ID = re.compile(r"[a-f0-9]{24}")
GROUP = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")
LINKS = ("client-edge-01", "client-edge-02", "edge-01-origin", "edge-02-origin")
TERMINAL = {"completed", "failed", "cancelled"}
DESTS = {"origin", "edge-01", "edge-02", "automatic"}
MAX_JSON = 48 * 1024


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


def network_plan(plan):
    need(isinstance(plan, list) and len(plan) <= 32, "Perfis de rede inválidos.")
    for item in plan:
        shape(item, ("link", "at_s", "delay_ms", "jitter_ms", "loss_pct", "mbps"),
              ("link", "at_s"))
        need(item["link"] in LINKS, "Enlace desconhecido.")
        number(item["at_s"], 0, 180)
        for name, high in (("delay_ms", 2000), ("jitter_ms", 1000), ("loss_pct", 100), ("mbps", 10000)):
            if name in item:
                number(item[name], 0, high)


def scenario(raw):
    raw = deepcopy(raw)
    shape(raw, ("schema_version", "environment", "condition", "mode", "repetitions", "browser",
                "network_plan", "load", "baseline_id"),
          ("schema_version", "environment", "condition", "mode", "load"))
    need(type(raw["schema_version"]) is int and raw["schema_version"] == 1 and raw["environment"] == "local",
         "Somente o ambiente local e o schema 1 são aceitos.")
    condition, mode = raw["condition"], raw["mode"]
    need(condition in ("A", "B", "C", "D", "R") and mode in ("scientific", "exploratory"),
         "Condição ou modo desconhecido.")
    repetitions = number(raw.setdefault("repetitions", 1), 1, 3, integer=True)
    browser = raw.setdefault("browser", False)
    need(type(browser) is bool, "O campo browser deve ser booleano.")
    need(mode != "scientific" or not browser, "Este protocolo científico reserva a demanda ao gerador.")
    need(mode != "exploratory" or (repetitions == 1 and condition != "D"),
         "Exploração usa uma rodada A, B ou C. O aquecimento integral exige destinos congelados.")
    network_plan(raw.setdefault("network_plan", []))
    if condition == "R":
        need(mode == "scientific" and repetitions == 1 and not raw["network_plan"] and not raw.get("baseline_id"),
             "R usa uma rodada científica local, sem baseline A, navegador ou emulação.")
    if raw.get("baseline_id") is not None:
        need(isinstance(raw["baseline_id"], str) and ID.fullmatch(raw["baseline_id"]),
             "Identificador de baseline inválido.")
    load = shape(raw["load"], ("schema_version", "name", "seed", "mode", "groups", "global_limits",
                              "destinations", "retries", "timeout_s", "retry_delay_s"),
                 ("schema_version", "name", "seed", "groups", "global_limits"))
    load["mode"] = "frozen" if mode == "scientific" else "exploratory"
    number(load["seed"], 0, 2**53-1, integer=True)
    caps = shape(load["global_limits"], ("clients", "connections", "rps", "mib", "duration_s"),
                 ("clients", "connections", "rps", "mib", "duration_s"))
    for field, hi in (("clients", 20), ("connections", 12), ("mib", 128), ("rps", 80)):
        number(caps[field], 1, hi, integer=field != "rps")
    number(caps["duration_s"], 1, 180)
    retries = number(load.get("retries", 0), 0, 2, integer=True)
    groups = load["groups"]
    need(isinstance(groups, list) and 1 <= len(groups) <= 10, "Quantidade de grupos inválida.")
    clients, objects = 0, 0
    for group in groups:
        validate_group(group)
        count = group["clients"]
        clients += count
        objects += count * group.get("max_requests", 25)
        if mode == "scientific" and condition != "R":
            need(group["destination"] != "automatic", "A matriz A/B/C/D exige rotas fixas por grupo.")
    need(clients <= caps["clients"], "Quantidade de clientes supera a cota do cenário.")
    # A preserva a demanda e usa a origem. B/C/D mantêm a mesma distribuição pelos Edges.
    if mode == "scientific" and condition == "A":
        for group in groups:
            group["destination"] = "origin"
    if mode == "scientific" and condition in ("B", "C", "D"):
        need(all(group["destination"] in {"edge-01", "edge-02"} for group in groups),
             "B, C e D exigem rotas fixas nos Edges.")
    if condition == "R":
        auto = [group for group in groups if group["destination"] == "automatic"]
        need(len(auto) == 1 and len(groups) > 1 and all(group["destination"] != "origin" for group in groups),
             "R exige um grupo automático e carga dirigida aos Edges.")
    rounds = repetitions
    byte_cap = caps["mib"] * rounds * 1024**2
    need(byte_cap <= 384 * 1024**2, "Orçamento total da campanha excedido.")
    demand_bound = 60 * 80 if mode == "exploratory" else objects
    budget = {"clients": caps["clients"], "initial_clients": clients, "connections": caps["connections"],
              "request_attempts": rounds*demand_bound*(retries+1), "bytes": byte_cap,
              "warm_bytes_cap": 64 * 1024**2 * rounds if condition in ("D", "R") else 0,
              "demand_seconds": rounds*caps["duration_s"], "warm_seconds_cap": 45*rounds if condition in ("D", "R") else 0,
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
        elif op == "browser":
            shape(raw, ("op", "run_id", "payload"), ("payload",))
            data = shape(raw["payload"], ("session_id", "source_id", "run_id", "metrics"), ("session_id", "metrics"))
            need(isinstance(data["session_id"], str) and re.fullmatch(r"[a-f0-9-]{32,36}", data["session_id"]),
                 "Sessão de navegador inválida.")
            metrics = shape(data["metrics"], ("startup_ms", "stall_count", "stall_seconds", "active_seconds",
                                               "rebuffering_ratio_percent", "bytes_received", "cache_statistics"))
            need(len(json.dumps(metrics).encode()) <= 2048, "Telemetria do navegador longa demais.")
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
