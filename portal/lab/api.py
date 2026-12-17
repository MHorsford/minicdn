"""Interface do spool local. O portal não executa processos nem acessa Docker."""
import json
import time
from .contract import command as validate_command
from pathlib import Path
import re

from fastapi import HTTPException, Request
from fastapi.responses import FileResponse

from controller.api import identity
from .contract import ID, MAX_JSON, heartbeat_fresh, read_json, scenario, send, supports_network

ROOT = Path("/experiments")
INBOX = Path("/experiment-inbox")
RUN_FILES = {"scenario.json", "state.json", "events.json", "resources.json", "browser.json", "inventory.json"}
ROUND_FILES = {"manifest.json", "trace.json", "summary.json", "requests.jsonl", "requests.json",
               "requests.csv", "resources.json", "events.json", "clients.json", "corpus.json",
               "warm.json", "origin.jsonl", "edges.jsonl", "attribution.json", "browser-requests.json", "w2.json", "w2-controller-final.json", "preparation.json", "baseline.json",
               "cache.json", "network.json", "controller.json", "routing.json", "wan.json", "wan-demand-start.json", "tcp.json"}


def guard(request):
    if identity(request) != "browser":
        raise HTTPException(403, "Controle de experimentos acessível pelo portal local.")


async def payload(request):
    if request.headers.get("content-type", "").split(";", 1)[0] != "application/json":
        raise HTTPException(415, "Envie JSON.")
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > MAX_JSON:
            raise HTTPException(413, "Corpo fora do orçamento.")
        data.extend(chunk)
    try:
        return json.loads(data)
    except ValueError as exc:
        raise HTTPException(422, "JSON inválido.") from exc


def run_path(run_id):
    if not ID.fullmatch(run_id):
        raise HTTPException(404, "ID de execução inválido.")
    return ROOT / "runs" / run_id


DEMO_TOOLS = {"band", "lat", "jit"}
DEMO_RECEIPTS = {}
DEMO_LAST_APPLY = 0.0


def is_demo(request):
    return request.headers.get("x-minicdn-public-demo") == "1"


def restrict_demo(raw):
    global DEMO_LAST_APPLY
    raw = validate_command(raw)
    op = raw["op"]
    data = raw.get("payload", {})
    tool = data.get("tool")

    state = read_json(ROOT / "platform.json", {})
    if state.get("active") or state.get("wan_experiment"):
        raise HTTPException(409, "Laboratorio ocupado.")

    if op == "quick-clients":
        cap = min(4, (state.get("quick", {}).get("wan_budget") or {}).get("clients", 4))
        if (state.get("environment") == "wan"
                and (state.get("inventory") or {}).get("edge_path") == "https-direct"
                and state.get("upstream") == "https://origin.example.invalid"
                and 1 <= data["count"] <= cap):
            return raw
        raise HTTPException(403, "Clientes fora do limite da demonstracao publica.")
    if op == "quick-release":
        if tool == "all" and data.get("session"):
            return raw
    elif op == "quick-reset":
        if tool in DEMO_TOOLS or tool == "clients" or (tool == "all" and data.get("session") is None):
            return raw
    elif op == "quick-network" and tool in DEMO_TOOLS:
        p = data["profile"]

        valid = (
            (p["link"] in ("client-edge-01", "client-edge-02")
             or (p["link"] == "client-origin"
                 and (tool == "lat" or (tool == "band" and p["direction"] == "reverse"))
                 and state.get("upstream") == "https://origin.example.invalid"
                 and (state.get("inventory") or {}).get("edge_path") == "https-direct"))
            and p["loss_pct"] == 0
            and p["delay_ms"] <= 500
            and p["jitter_ms"] <= 100
            and (p["rate_mbps"] is None or p["rate_mbps"] <= 20)
            and p["duration_s"] == 180
            and p["offset_s"] == 0
            and p["queue_packets"] == 1000
            and p["seed"] is None
        )

        valid = valid and (
            (tool == "band" and p["rate_mbps"] is not None
             and p["delay_ms"] == p["jitter_ms"] == 0)
            or (tool == "lat" and p["rate_mbps"] is None
                and p["jitter_ms"] == 0)
            or (tool == "jit" and p["rate_mbps"] is None)
        )

        if valid:
            now = time.monotonic()
            if now - DEMO_LAST_APPLY < 2:
                raise HTTPException(429, "Aguarde a intervencao anterior.")
            DEMO_LAST_APPLY = now
            return raw

    raise HTTPException(403, "Operacao indisponivel na demonstracao publica.")


def install(app):
    @app.get("/api/lab")
    async def platform(request: Request):
        guard(request)
        state = read_json(ROOT / "platform.json", {})
        return {**state, "online": bool(heartbeat_fresh(ROOT)), "environment": state.get("environment", "local")}

    @app.post("/api/lab/scenario")
    async def validate(request: Request):
        guard(request)
        data = await payload(request)
        try:
            clean, budget = scenario(data)
            platform = read_json(ROOT / "platform.json", {})
            if clean["environment"] != platform.get("environment", "local"):
                raise ValueError("O cenário não corresponde ao ambiente selecionado.")
            supports_network(clean["network_plan"], platform.get("netem", {}))
            return {"scenario": clean, "budget": budget}
        except (TypeError, ValueError) as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.post("/api/lab/commands", status_code=202)
    async def command(request: Request):
        guard(request)
        if not heartbeat_fresh(ROOT):
            raise HTTPException(503, "Executor local indisponível.")
        raw = await payload(request)
        try:
            if is_demo(request):
                raw = restrict_demo(raw)
            receipt = send(INBOX, raw)
            if is_demo(request):
                DEMO_RECEIPTS[receipt] = time.monotonic()
                while len(DEMO_RECEIPTS) > 256:
                    DEMO_RECEIPTS.pop(next(iter(DEMO_RECEIPTS)))
            return {"receipt": receipt}
        except (TypeError, ValueError) as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.get("/api/lab/receipts/{receipt}")
    async def receipt(request: Request, receipt: str):
        guard(request)
        if not ID.fullmatch(receipt):
            raise HTTPException(404, "Recibo inválido.")
        if is_demo(request):
            created = DEMO_RECEIPTS.get(receipt)
            if created is None or time.monotonic() - created > 1800:
                raise HTTPException(404, "Recibo indisponivel.")
        return read_json(ROOT / "receipts" / (receipt + ".json"), {"status": "pending"})

    @app.get("/api/lab/runs")
    async def history(request: Request):
        guard(request)
        files = sorted((ROOT / "runs").glob("*/state.json"), key=lambda p: p.stat().st_mtime, reverse=True)
        return {"runs": [read_json(file) for file in files[:100]]}

    @app.get("/api/lab/runs/{run_id}")
    async def result(request: Request, run_id: str):
        guard(request)
        found = read_json(run_path(run_id) / "state.json")
        if found is None:
            raise HTTPException(404, "Execução desconhecida.")
        return found

    @app.get("/api/lab/runs/{run_id}/files/{part}/{name}")
    async def artifact(request: Request, run_id: str, part: str, name: str):
        guard(request)
        root = run_path(run_id)
        if part == "run" and name in RUN_FILES:
            file = root / name
        elif re.fullmatch(r"r[1-3]", part) and name in ROUND_FILES:
            file = root / part / name
        else:
            raise HTTPException(404, "Artefato fora do contrato.")
        if not file.is_file() or file.is_symlink():
            raise HTTPException(404, "Artefato indisponível.")
        return FileResponse(file, filename=name)
