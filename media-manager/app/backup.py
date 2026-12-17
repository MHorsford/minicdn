"""Exportação do volume e do catálogo com acesso exclusivo ao estado."""

from contextlib import closing
from pathlib import Path, PurePosixPath
import sqlite3
import sys
import tarfile
from tempfile import TemporaryDirectory

from .adaptive import inspect_adaptive
from .catalog import SCHEMA_VERSION
from .covers import NAME as COVER_NAME, revision as cover_revision
from .jobs import IDENTIFIER
from .storage import exclusive_state
from .transcoder import SEGMENT, MediaError, inspect_hls

TREES = ("media/public/videos", "media/staging", "state/uploads")
DATABASE = "state/catalog.sqlite3"
RESTORE_MARKER = Path("/state/.restore-incomplete")


def export():
    if RESTORE_MARKER.exists():
        raise SystemExit("Restauração incompleta. Preserve os volumes para diagnóstico.")
    with TemporaryDirectory() as work:
        copy = Path(work) / "catalog.sqlite3"
        with closing(sqlite3.connect(f"file:/{DATABASE}?mode=ro", uri=True)) as source:
            with closing(sqlite3.connect(copy)) as destination:
                source.backup(destination)
        with tarfile.open(fileobj=sys.stdout.buffer, mode="w|gz", compresslevel=1) as archive:
            archive.add(copy, arcname=DATABASE, recursive=False)
            for tree in TREES:
                archive.add(Path("/") / tree, arcname=tree)


def validate_restore(database, videos, legacy_only=False):
    with closing(sqlite3.connect(f"file:{database}?mode=ro&immutable=1", uri=True)) as db:
        if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise SystemExit("A verificação de integridade do SQLite falhou.")
        schema = db.execute("PRAGMA user_version").fetchone()[0]
        if schema not in (0, SCHEMA_VERSION) or (legacy_only and schema != 0):
            raise SystemExit("Versão do catálogo incompatível com o destino.")
        variant_fields = "stream_type,variants_json" if schema else "'fixed',NULL"
        published = db.execute(
            f"SELECT id,version,segments,bytes,{variant_fields} FROM media WHERE status='publicado'"
        ).fetchall()
    expected = {(media_id, version) for media_id, version, *_ in published}
    found = {(media.name, version.name)
             for media in videos.iterdir() if media.is_dir() and IDENTIFIER.fullmatch(media.name)
             for version in media.iterdir() if version.is_dir() and IDENTIFIER.fullmatch(version.name)}
    if expected != found:
        raise SystemExit("Há publicações sem correspondência entre o catálogo e o backup.")
    for media_id, version, segments, size, stream_type, variants in published:
        if not (IDENTIFIER.fullmatch(media_id) and IDENTIFIER.fullmatch(version)):
            raise SystemExit("Identificador inválido na mídia publicada do backup.")
        root = videos / media_id / version
        try:
            if stream_type == "adaptive":
                found, referenced = inspect_adaptive(root)
                entries = {entry.relative_to(root).as_posix() for entry in root.rglob("*")
                           if not entry.is_dir()}
                if cover_revision(root):
                    entries.discard(COVER_NAME)
                dirs = {entry.name for entry in root.iterdir() if entry.is_dir()}
                if (dirs != {name.partition("/")[0] for name in referenced if "/" in name}
                        or any(entry.is_dir() for folder in dirs for entry in (root / folder).iterdir())
                        or variants != found["variants_json"]):
                    raise MediaError("Representações divergentes no backup.")
            elif stream_type == "fixed" and variants is None:
                found, referenced = inspect_hls(root)
                entries = {entry.name for entry in root.iterdir() if SEGMENT.fullmatch(entry.name)}
                if (root / "master.m3u8").exists() or any(entry.is_dir() for entry in root.iterdir()):
                    raise MediaError("Layout incompatível em publicação fixa.")
            else:
                raise MediaError("Tipo de mídia incompatível no backup.")
        except (MediaError, OSError, ValueError) as error:
            raise SystemExit("Há mídia publicada incompleta no backup.") from error
        if entries != referenced or (segments, size) != (found["segments"], found["bytes"]):
            raise SystemExit("Catálogo e HLS restaurados divergem.")


def restore(legacy_only=False):
    if (RESTORE_MARKER.exists() or Path("/", DATABASE).exists()
            or any(any(Path("/", tree).iterdir()) for tree in TREES)):
        raise SystemExit("A restauração exige volumes vazios. Use outro nome de projeto Compose.")
    RESTORE_MARKER.touch(exist_ok=False)
    workspaces = {volume: Path(f"/{volume}/.restore") for volume in ("media", "state")}
    for directory in workspaces.values():
        directory.mkdir(mode=0o700)
    seen = set()
    with tarfile.open(fileobj=sys.stdin.buffer, mode="r|gz") as archive:
        for item in archive:
            path = PurePosixPath(item.name)
            allowed = any(path == PurePosixPath(tree) or PurePosixPath(tree) in path.parents
                          for tree in TREES)
            if (path.is_absolute() or ".." in path.parts or path in seen or
                    not (allowed or str(path) == DATABASE and item.isfile()) or
                    not (item.isdir() or item.isfile())):
                raise SystemExit("Caminho ou tipo de arquivo inválido no backup.")
            volume, *relative = path.parts
            member = item.replace(name=str(PurePosixPath(*relative)), deep=False)
            archive.extract(member, path=workspaces[volume], filter="data", set_attrs=False)
            seen.add(path)
    if PurePosixPath(DATABASE) not in seen:
        raise SystemExit("Catálogo ausente no backup.")
    database = workspaces["state"] / "catalog.sqlite3"
    videos = workspaces["media"] / "public/videos"
    validate_restore(database, videos, legacy_only)
    for relative in ("state/uploads", "media/staging", "media/public/videos"):
        volume, *components = PurePosixPath(relative).parts
        restored = workspaces[volume].joinpath(*components)
        restored.chmod(0o755 if relative == "media/public/videos" else 0o700)
    database.replace(Path("/", DATABASE))
    (workspaces["state"] / "uploads").replace(Path("/state/uploads"))
    (workspaces["media"] / "staging").replace(Path("/media/staging"))
    # O Origin só observa a coleção após a última troca, em seu próprio volume.
    videos.replace(Path("/media/public/videos"))
    (workspaces["media"] / "public").rmdir()
    for directory in workspaces.values():
        directory.rmdir()
    RESTORE_MARKER.unlink()


if __name__ == "__main__":
    try:
        with exclusive_state(Path("/state")):
            {"export": export, "import": restore,
             "import-fixed": lambda: restore(legacy_only=True)}[sys.argv[1]]()
    except (RuntimeError, OSError, sqlite3.Error, tarfile.TarError) as error:
        raise SystemExit(f"Falha ao operar o backup ({type(error).__name__}). Confira serviços, volumes e arquivo.") from error
