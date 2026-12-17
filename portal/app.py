
"""Configuração pública e ativos locais do portal."""
import os
from pathlib import Path
import re
from urllib.parse import urlsplit

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from controller.api import install, lifespan

ROOT = Path(__file__).parent
BASE_URL = re.compile(r"https?://[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?(?::[0-9]{1,5})?")


def source(value):
    if not BASE_URL.fullmatch(value):
        raise ValueError("Configure uma origem HTTP(S) sem caminho, credenciais ou parâmetros.")
    parsed = urlsplit(value)
    if parsed.scheme == "http" and parsed.hostname not in {"127.0.0.1", "localhost"}:
        raise ValueError("A origem fora do loopback exige HTTPS.")
    if parsed.port == 0:
        raise ValueError("Porta inválida.")
    return value


wan = os.getenv("EXPERIMENT_WAN") == "1"
catalog_origin = source(os.getenv("PORTAL_CATALOG_ORIGIN", ""))
sources = [
    {"id": "origin", "label": "Origin direto", "url": source(os.getenv("PORTAL_DIRECT_ORIGIN") or catalog_origin)},
    {"id": "edge-01", "label": "Edge 01", "url": source(os.getenv("PORTAL_EDGE_01", "http://127.0.0.1:8081"))},
    {"id": "edge-02", "label": "Edge 02", "url": source(os.getenv("PORTAL_EDGE_02", "http://127.0.0.1:8082"))},
]
experiment_origin = "http://127.0.0.1:47080" if wan else None
experiment_catalog = "http://127.0.0.1:47089" if wan else None
allowed = " ".join(sorted({url for url in (catalog_origin, experiment_origin, experiment_catalog,
                                          *(item["url"] for item in sources)) if url}))
controller_enabled = os.getenv("CONTROLLER_LOCAL") == "1"
experiment_enabled = os.getenv("EXPERIMENT_LOCAL") == "1" and controller_enabled
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan(controller_enabled))
if controller_enabled:
    from controller.settings import NODES
    if any(item["url"] != NODES[item["id"]]["browser"] for item in sources if item["id"] in NODES):
        raise ValueError("Controller exige as portas locais dos Edges de laboratório.")
    install(app)
if experiment_enabled:
    from lab.api import install as install_lab
    install_lab(app)
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")


@app.middleware("http")
async def headers(request, call_next):
    response = await call_next(request)
    response.headers.update({
        "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; "
        f"connect-src 'self' {allowed}; img-src 'self' {catalog_origin}; media-src blob:; base-uri 'none'; frame-ancestors 'none'; form-action 'none'",
        "Referrer-Policy": "no-referrer",
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "no-store",
    })
    return response


@app.get("/")
def home():
    return FileResponse(ROOT / "index.html")


@app.get("/config.json")
def config():
    return {"catalog_origin": catalog_origin, "sources": sources, "controller": controller_enabled,
            "experiment": experiment_enabled, "experiment_origin": experiment_origin,
            "experiment_catalog": experiment_catalog, "environment": "wan" if wan else "local" if controller_enabled else "normal"}


@app.get("/healthz")
def health():
    return {"status": "ok"}
