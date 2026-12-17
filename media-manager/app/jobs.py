import logging
from pathlib import Path
from tempfile import NamedTemporaryFile
import re
import shutil
import sqlite3
from threading import Event, Lock, Thread
from uuid import uuid4

from .adaptive import inspect_adaptive, transcode_adaptive
from .config import PROFILES
from .covers import NAME as COVER_NAME, normalize as normalize_cover, revision as cover_revision
from .transcoder import SEGMENT, MediaError, MediaInterrupted, inspect_hls, transcode

LOGGER = logging.getLogger("uvicorn.error")
IDENTIFIER = re.compile(r"[a-f0-9]{32}")


class Jobs:
    def __init__(self, settings, catalog):
        self.settings = settings
        self.catalog = catalog
        self.stop = Event()
        self.ready = Event()
        self.deletion_lock = Lock()
        self.worker = Thread(target=self.run, name="ffmpeg-worker", daemon=True)

    def source(self, media_id):
        return self.settings.uploads / f"{media_id}.mp4"

    def destination(self, row):
        return self.settings.videos / row["id"] / row["version"]

    def pending_cover(self, media_id):
        return self.settings.uploads / f"{media_id}.jpg"

    def stage_cover(self, media_id, image, mime):
        with self.deletion_lock:
            self.pending_cover(media_id).write_bytes(normalize_cover(image, mime))

    def change_cover(self, media_id, image=None, mime=None):
        with self.deletion_lock:
            row = self.catalog.get(media_id)
            if not row or row["status"] != "publicado":
                return False
            target = self.destination(row)
            if target.is_symlink() or target.parent.is_symlink() or not target.is_dir():
                return False
            path = target / COVER_NAME
            if image is None:
                path.unlink(missing_ok=True)
            else:
                encoded = normalize_cover(image, mime)
                with NamedTemporaryFile(dir=self.settings.staging, delete=False) as temporary:
                    staged = Path(temporary.name)
                    try:
                        temporary.write(encoded)
                        temporary.flush()
                        staged.chmod(0o644)
                        staged.replace(path)
                    finally:
                        staged.unlink(missing_ok=True)
            return True

    def cleanup(self, media_id):
        self.pending_cover(media_id).unlink(missing_ok=True)
        self.source(media_id).unlink(missing_ok=True)
        self.remove_entry(self.settings.staging / media_id)

    @staticmethod
    def remove_entry(path):
        if path.is_symlink():
            path.unlink()
        elif path.is_dir():
            shutil.rmtree(path)
        else:
            path.unlink(missing_ok=True)

    def finish_delete(self, row):
        media_id = row["id"]
        parent = self.destination(row).parent
        tomb = self.settings.staging / f"deleted-{media_id}"
        # Resíduo de uma transição anterior pode coexistir com a pasta pública.
        self.remove_entry(tomb)
        if parent.exists() or parent.is_symlink():
            parent.rename(tomb)
            self.remove_entry(tomb)
        self.cleanup(media_id)
        self.catalog.delete(media_id)

    def remove(self, row):
        with self.deletion_lock:
            if not self.catalog.start_delete(row["id"]):
                # Outra exclusão pode ter terminado desde que a API leu a linha.
                return self.catalog.get(row["id"]) is None
            self.finish_delete(row)
            return True

    def inspect_version(self, path, row):
        if (path.parent.is_symlink() or path.is_symlink()
                or (path / "index.m3u8").is_symlink()):
            raise MediaError("Publicação contém link simbólico.")
        if row["stream_type"] == "adaptive":
            meta, referenced = inspect_adaptive(path)
            if meta["variants_json"] != row["variants_json"]:
                raise MediaError("Representações ABR divergem do catálogo.")
            directories = {item.partition("/")[0] for item in referenced if "/" in item}
            for entry in path.iterdir():
                if entry.name in directories:
                    for child in entry.iterdir():
                        if f"{entry.name}/{child.name}" not in referenced:
                            self.quarantine(child, "extra-abr", self.settings.staging)
                elif entry.name == COVER_NAME and cover_revision(path):
                    continue
                elif entry.name not in referenced:
                    self.quarantine(entry, "extra-abr", self.settings.staging)
            return meta
        if any((path / name).exists() or (path / name).is_symlink()
               for name in ("master.m3u8", *PROFILES)):
            raise MediaError("Layout adaptativo incompatível com o registro fixo.")
        meta, referenced = inspect_hls(path)
        for entry in path.iterdir():
            if SEGMENT.fullmatch(entry.name) and entry.name not in referenced:
                self.quarantine(entry, f"extra-{path.parent.name}-{path.name}-{entry.name}",
                                self.settings.staging)
        return meta

    def finish_publication(self, row):
        media_id = row["id"]
        target = self.destination(row)
        stage = self.settings.staging / media_id
        try:
            if not row["width"] or not row["height"]:
                raise MediaError("Publicação sem metadados.")
            if target.exists() or target.is_symlink() or target.parent.is_symlink():
                meta = self.inspect_version(target, row)
            elif row["status"] == "publicando":
                cover = self.pending_cover(media_id)
                if cover.is_file() and not cover.is_symlink():
                    shutil.copyfile(cover, stage / COVER_NAME)
                meta = self.inspect_version(stage, row)
                target.parent.mkdir(mode=0o755, exist_ok=True)
                stage.rename(target)
            else:
                raise MediaError("Publicação ausente.")
        except (FileNotFoundError, IsADirectoryError, NotADirectoryError, MediaError, ValueError):
            self.abandon(row, "Upload ou publicação interrompida. Envie o original novamente.")
            return False

        # Se o SQL falhar após o rename, a próxima tentativa lê o destino existente.
        recorded = {"status": "publicado", "error": None, **self.clear_progress(), **meta}
        if any(row.get(key) != value for key, value in recorded.items()):
            self.catalog.update(media_id, **recorded)
        self.cleanup(media_id)
        return True

    @staticmethod
    def clear_progress():
        return dict(progress_seconds=None, active_profile=None, variant_number=None,
                    variant_total=None, variant_seconds=None)

    def abandon(self, row, message):
        media_id = row["id"]
        parent = self.destination(row).parent
        if parent.is_symlink():
            self.quarantine(parent, f"public-{media_id}", self.settings.staging)
        else:
            self.quarantine(self.destination(row), f"public-{media_id}-{row['version']}",
                            self.settings.staging)
            if parent.is_dir() and not any(parent.iterdir()):
                parent.rmdir()
        self.quarantine(self.settings.staging / media_id, f"staging-{media_id}", self.settings.staging)
        self.quarantine(self.source(media_id), f"upload-{media_id}", self.settings.uploads)
        self.pending_cover(media_id).unlink(missing_ok=True)
        self.catalog.update(media_id, status="falhou", error=message, **self.clear_progress())

    def recover(self):
        queued = set()
        published = {}
        for row in self.catalog.list(include_internal=True):
            media_id = row["id"]
            if row["status"] == "removendo":
                self.finish_delete(row)
            elif row["status"] == "aguardando":
                source = self.source(media_id)
                if source.is_file() and not source.is_symlink():
                    queued.add(media_id)
                else:
                    self.abandon(row, "Original temporário ausente. Envie o vídeo novamente.")
            elif row["status"] == "recebido":
                self.abandon(row, "Upload interrompido. Envie o original novamente.")
            elif row["status"] in {"processando", "publicando", "publicado"}:
                if self.finish_publication(row):
                    published[media_id] = row["version"]
        self.quarantine_orphans(published, queued)

    def quarantine_orphans(self, published, queued):
        for media in self.settings.videos.iterdir():
            if not IDENTIFIER.fullmatch(media.name):
                continue
            version = published.get(media.name)
            if version is None:
                self.quarantine(media, f"public-{media.name}", self.settings.staging)
                continue
            for entry in media.iterdir():
                if IDENTIFIER.fullmatch(entry.name) and entry.name != version:
                    self.quarantine(entry, f"public-{media.name}-{entry.name}", self.settings.staging)
        for entry in self.settings.staging.iterdir():
            prefix, _, media_id = entry.name.partition("-")
            if prefix == "deleted" and IDENTIFIER.fullmatch(media_id):
                self.quarantine(entry, f"legacy-{media_id}", self.settings.staging)
            elif IDENTIFIER.fullmatch(entry.name):
                self.quarantine(entry, f"staging-{entry.name}", self.settings.staging)
        for cover in self.settings.uploads.glob("*.jpg"):
            if IDENTIFIER.fullmatch(cover.stem) and cover.stem not in queued:
                self.quarantine(cover, f"cover-{cover.stem}", self.settings.uploads)
        for source in self.settings.uploads.glob("*.mp4"):
            if IDENTIFIER.fullmatch(source.stem) and source.stem not in queued:
                self.quarantine(source, f"upload-{source.stem}", self.settings.uploads)

    @staticmethod
    def quarantine(source, label, private_root):
        if not source.exists() and not source.is_symlink():
            return
        directory = private_root / "quarantine"
        directory.mkdir(mode=0o700, exist_ok=True)
        if directory.is_symlink():
            raise RuntimeError("Diretório de quarentena inválido")
        source.rename(directory / f"{label}-{uuid4().hex}")
        LOGGER.warning("Mídia movida para quarentena: %s", label)

    def process(self, row):
        media_id = row["id"]
        stage = self.settings.staging / media_id
        try:
            stage.mkdir(mode=0o755)
            adaptive = row["stream_type"] == "adaptive"
            encode = transcode_adaptive if adaptive else transcode
            meta = encode(self.source(media_id), stage, row, self.settings, self.stop,
                          lambda **fields: self.catalog.update(media_id, **fields))
        except (MediaInterrupted, OSError) as error:
            message = str(error) if isinstance(error, MediaInterrupted) else "Falha de E/S durante a conversão."
            self.abandon(row, message)
            return
        except MediaError as error:
            if adaptive:
                self.abandon(row, str(error))
            else:
                self.catalog.update(media_id, status="falhou", error=str(error), **self.clear_progress())
                self.cleanup(media_id)
            LOGGER.warning("Conversão recusada id=%s: %s", media_id, error)
            return
        try:
            self.catalog.update(media_id, status="publicando", **meta)
        except sqlite3.Error:
            # Sem intenção durável, o staging fica privado para recuperação.
            self.abandon(row, "Falha ao gravar a intenção de publicação no catálogo.")
            raise
        self.finish_publication({**row, **meta, "status": "publicando"})

    def retry_transitions(self):
        for row in self.catalog.pending_transitions():
            try:
                if row["status"] == "publicando":
                    self.finish_publication(row)
                else:
                    with self.deletion_lock:
                        current = self.catalog.get(row["id"])
                        if current and current["status"] == "removendo":
                            self.finish_delete(current)
            except (OSError, sqlite3.Error) as error:
                LOGGER.warning("Transição pendente id=%s (%s).", row["id"], type(error).__name__)

    def run(self):
        while not self.stop.is_set():
            self.ready.clear()
            try:
                self.retry_transitions()
                row = self.catalog.claim()
                if row:
                    self.process(row)
                    continue
            except Exception as error:
                LOGGER.error("Falha do trabalhador (%s).", type(error).__name__)
            self.ready.wait(1)
