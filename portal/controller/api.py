"""API FastAPI local e ciclo de vida do monitor."""
from collections import deque
from contextlib import asynccontextmanager
import asyncio
import json
import os
import time

from fastapi import HTTPException, Request
from pydantic import ValidationError

from .core import Controller, Unavailable
from .models import DirectPresence, Heartbeat, Metrics, OpenSession, Optimization, Probes, Reassign
from .monitor import HEX, monitor
from .settings import BROWSER_HOST, GENERATOR_HOST, GENERATOR_PEER, INGRESS_PEER, Settings


def lifespan(enabled):
    @asynccontextmanager
    async def setup(app):
        worker = None
        if enabled:
            app.state.controller = Controller(Settings.load(os.getenv("CONTROLLER_SETTINGS")))
            worker = asyncio.create_task(monitor(app.state.controller))
        try:
            yield
        finally:
            if worker:
                app.state.controller.stop.set()
                await worker
    return setup


def identity(request):
    host = request.headers.get("host")
    origin = request.headers.get("origin")
    if request.headers.get("x-minicdn-control") != "1":
        raise HTTPException(403, "Cabeçalho de controle obrigatório.")
    if (host == BROWSER_HOST and origin in (None, f"http://{BROWSER_HOST}") and
            request.headers.get("sec-fetch-site") in (None, "same-origin") and
            request.client and request.client.host == INGRESS_PEER):
        return "browser"
    if host == GENERATOR_HOST and origin is None and request.client and request.client.host == GENERATOR_PEER:
        return "generator"
    raise HTTPException(403, "Host, origem ou cliente fora do laboratório.")


async def payload(request, model):
    if request.headers.get("content-type", "").split(";", 1)[0] != "application/json":
        raise HTTPException(415, "Envie JSON.")
    buf = bytearray()
    async for chunk in request.stream():
        if len(buf) + len(chunk) > 8192:
            raise HTTPException(413, "Corpo excede o limite.")
        buf.extend(chunk)
    try:
        return model.model_validate(json.loads(buf))
    except (ValidationError, ValueError, UnicodeError):
        raise HTTPException(422, "Campos fora do contrato.") from None


def install(app):
    ingress = {"browser": deque(), "generator": deque()}

    async def access(request, action, model=None, sid=None):
        kind = identity(request)
        now = time.monotonic()
        arrivals = ingress[kind]
        while arrivals and now - arrivals[0] >= 1:
            arrivals.popleft()
        if len(arrivals) >= 100:
            raise HTTPException(429, "Limite de controle.")
        arrivals.append(now)
        value = await payload(request, model) if model else None
        core = request.app.state.controller
        async with core.lock:
            now = core.clock()
            core.expire(now)
            session = core.sessions.get(sid)
            if sid is not None and (not HEX.fullmatch(sid) or not session or session.kind != kind):
                if action == "delete" and HEX.fullmatch(sid):
                    return {"state": "ended"}
                raise HTTPException(404, "Sessão desconhecida.")
            try:
                if action in ("presence", "presence-list"):
                    if kind != "browser":
                        raise HTTPException(403, "Presença exclusiva do navegador.")
                    if action == "presence":
                        return core.presence(value, now)
                    return {"active": core.browser_counts(now)}
                if action == "list":
                    return core.dashboard(now)
                if action == "open":
                    return core.reserve(kind, value, now)
                if action == "probes":
                    core.observe(kind, value, now)
                if action == "delete":
                    core.leave(session, now)
                    return {"state": session.state}
                if action == "heartbeat":
                    if session.state in ("expired", "ended"):
                        raise HTTPException(410, "Sessão encerrada ou expirada.")
                    session.touched, session.state = now, value.state
                    return {"state": session.state}
                if action == "metrics":
                    core.record(session, value, now)
                if action == "optimize":
                    return core.optimize(session, value, now)
                if action == "reassign":
                    return core.failover(session, value, now)
                return {"status": "ok"}
            except Unavailable as exc:
                raise HTTPException(503, str(exc)) from exc
            except ValueError as exc:
                raise HTTPException(409, str(exc)) from exc

    @app.get("/api/presence")
    async def presence_list(request: Request):
        return await access(request, "presence-list")

    @app.post("/api/presence")
    async def presence(request: Request):
        return await access(request, "presence", DirectPresence)

    @app.get("/api/edges")
    async def edges(request: Request):
        return await access(request, "list")

    @app.post("/api/sessions", status_code=201)
    async def new(request: Request):
        return await access(request, "open", OpenSession)

    @app.post("/api/observations")
    async def probes(request: Request):
        return await access(request, "probes", Probes)

    @app.post("/api/sessions/{sid}/heartbeat")
    async def heartbeat(request: Request, sid: str):
        return await access(request, "heartbeat", Heartbeat, sid)

    @app.post("/api/sessions/{sid}/metrics")
    async def metrics(request: Request, sid: str):
        return await access(request, "metrics", Metrics, sid)

    @app.post("/api/sessions/{sid}/reassign")
    async def reassign(request: Request, sid: str):
        return await access(request, "reassign", Reassign, sid)

    @app.post("/api/sessions/{sid}/optimize")
    async def optimize(request: Request, sid: str):
        return await access(request, "optimize", Optimization, sid)

    @app.delete("/api/sessions/{sid}")
    async def close(request: Request, sid: str):
        return await access(request, "delete", sid=sid)
