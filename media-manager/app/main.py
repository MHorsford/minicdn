import asyncio
from contextlib import asynccontextmanager
import json
import logging
import os
import sqlite3
from uuid import uuid4

from fastapi import Depends, FastAPI, HTTPException, Path, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .catalog import Catalog
from .config import Settings
from .covers import CoverError, FORMATS, LIMIT, public_path
from starlette.requests import ClientDisconnect
from .jobs import Jobs
from .public_catalog import router as public_catalog
from .security import require_admin, require_mutation
from .storage import exclusive_state
from .uploads import receive_upload


@asynccontextmanager
async def lifespan(app):
    os.umask(0o022)
    settings = Settings()
    for directory in (settings.uploads, settings.staging, settings.videos):
        directory.mkdir(parents=True, exist_ok=True)
    if settings.staging.stat().st_dev != settings.videos.stat().st_dev:
        raise RuntimeError("Staging e publicação devem compartilhar o filesystem")
    with exclusive_state(settings.state):
        if (settings.state / ".restore-incomplete").exists():
            raise RuntimeError("Restauração incompleta. Use volumes recuperados e verificados.")
        catalog = Catalog(settings.database)
        jobs = Jobs(settings, catalog)
        jobs.recover()
        app.state.settings = settings
        app.state.catalog = catalog
        app.state.jobs = jobs
        jobs.worker.start()
        try:
            yield
        finally:
            jobs.stop.set()
            jobs.ready.set()
            await asyncio.to_thread(jobs.worker.join)


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory="static"), name="static")
app.include_router(public_catalog)


@app.middleware("http")
async def response_headers(request, call_next):
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Frame-Options"] = "DENY"
    origin = request.app.state.settings.origin
    response.headers["Content-Security-Policy"] = (
        "default-src 'none'; script-src 'self'; style-src 'self'; "
        f"connect-src 'self' {origin}; media-src blob: {origin}; img-src blob: {origin}; "
        "worker-src blob:; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
    )
    return response


@app.exception_handler(sqlite3.Error)
async def database_error(_request, error):
    code = getattr(error, "sqlite_errorname", type(error).__name__)
    logging.getLogger("uvicorn.error").warning("SQLite indisponível (%s).", code)
    return JSONResponse({"detail": "Catálogo indisponível. Tente novamente."}, status_code=503)


@app.get("/healthz")
def health(request: Request):
    request.app.state.catalog.ping()
    return {"status": "ok"}


@app.get("/", dependencies=[Depends(require_admin)])
def panel():
    return FileResponse("templates/index.html")


def representation(row, settings):
    fields = {key: value for key, value in row.items() if key not in {"version", "variants_json"}}
    adaptive = row["stream_type"] == "adaptive"
    manifest = "master.m3u8" if adaptive else "index.m3u8"
    if adaptive and row["status"] == "publicado":
        fields["qualities"] = json.loads(row["variants_json"])
    path = f"/videos/{row['id']}/{row['version']}/{manifest}"
    fields["hls_url"] = settings.origin + path if row["status"] == "publicado" else None
    if row["status"] == "publicado":
        cover = public_path(row, settings.videos)
        fields["thumbnail_url"] = settings.origin + cover if cover else None
    return fields


@app.get("/api/media", dependencies=[Depends(require_admin)])
def list_media(request: Request):
    return [representation(row, request.app.state.settings)
            for row in request.app.state.catalog.list()]


@app.post("/api/media", status_code=202, dependencies=[Depends(require_mutation)])
async def upload(request: Request):
    state = request.app.state
    media_id = uuid4().hex
    if not state.catalog.reserve(media_id, uuid4().hex, state.settings.max_pending):
        raise HTTPException(429, "Fila cheia. Aguarde uma conversão terminar.", headers={"Retry-After": "5"})
    accepted = False
    try:
        values, image, mime = await receive_upload(request, state.jobs.source(media_id), state.settings)
        if image:
            await asyncio.to_thread(state.jobs.stage_cover, media_id, image, mime)
        state.catalog.update(media_id, status="aguardando", **values)
        accepted = True
    except CoverError as error:
        raise HTTPException(422, str(error)) from error
    except OSError as error:
        raise HTTPException(507, "Não foi possível salvar o arquivo do upload.") from error
    finally:
        if not accepted:
            state.jobs.cleanup(media_id)
            state.catalog.delete(media_id)
    state.jobs.ready.set()
    return {"id": media_id, "status": "aguardando", "status_url": f"/api/media/{media_id}"}


def find_media(request, media_id):
    row = request.app.state.catalog.get(media_id)
    if not row or row["status"] == "removendo":
        raise HTTPException(404, "Vídeo não encontrado.")
    return row


@app.get("/api/media/{media_id}", dependencies=[Depends(require_admin)])
def get_media(request: Request, media_id: str = Path(pattern=r"^[a-f0-9]{32}$")):
    return representation(find_media(request, media_id), request.app.state.settings)


@app.put("/api/media/{media_id}/cover", status_code=204, dependencies=[Depends(require_mutation)])
async def put_cover(request: Request, media_id: str = Path(pattern=r"^[a-f0-9]{32}$")):
    mime = request.headers.get("content-type", "").lower()
    if mime not in FORMATS:
        raise HTTPException(415, "Use uma imagem JPEG, PNG ou WebP.")
    data = bytearray()
    try:
        async with asyncio.timeout(15):
            async for chunk in request.stream():
                if len(data) + len(chunk) > LIMIT:
                    raise HTTPException(413, "A capa deve ter até 3 MiB.")
                data.extend(chunk)
    except TimeoutError as error:
        raise HTTPException(408, "Tempo de envio da capa esgotado.") from error
    except ClientDisconnect as error:
        raise HTTPException(400, "Envio da capa interrompido.") from error
    if not data:
        raise HTTPException(400, "Escolha uma imagem.")
    try:
        saved = await asyncio.to_thread(request.app.state.jobs.change_cover, media_id, bytes(data), mime)
    except CoverError as error:
        raise HTTPException(422, str(error)) from error
    except OSError as error:
        raise HTTPException(503, "Não foi possível salvar a capa.") from error
    if not saved:
        raise HTTPException(404, "Vídeo publicado não encontrado.")


@app.delete("/api/media/{media_id}/cover", status_code=204, dependencies=[Depends(require_mutation)])
def delete_cover(request: Request, media_id: str = Path(pattern=r"^[a-f0-9]{32}$")):
    if not request.app.state.jobs.change_cover(media_id):
        raise HTTPException(404, "Vídeo publicado não encontrado.")


@app.delete("/api/media/{media_id}", status_code=204, dependencies=[Depends(require_mutation)])
def delete_media(request: Request, media_id: str = Path(pattern=r"^[a-f0-9]{32}$")):
    jobs = request.app.state.jobs
    row = jobs.catalog.get(media_id)
    if not row:
        raise HTTPException(404, "Vídeo não encontrado.")
    try:
        if not jobs.remove(row):
            raise HTTPException(409, "Aguarde o upload e a conversão terminarem.")
    except OSError as error:
        jobs.ready.set()
        raise HTTPException(503, "Remoção interrompida. Tente novamente ou reinicie o serviço.") from error
