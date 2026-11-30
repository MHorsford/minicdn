"""Interface do spool local. O portal não executa processos nem acessa Docker."""
import json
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
               "warm.json", "origin.jsonl", "edges.jsonl", "attribution.json", "baseline.json",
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
            return {"receipt": send(INBOX, raw)}
        except (TypeError, ValueError) as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.get("/api/lab/receipts/{receipt}")
    async def receipt(request: Request, receipt: str):
        guard(request)
        if not ID.fullmatch(receipt):
            raise HTTPException(404, "Recibo inválido.")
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
