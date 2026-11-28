from contextlib import contextmanager
import sqlite3
from threading import Lock


SCHEMA_VERSION = 1
ABR_COLUMNS = (
    "stream_type TEXT NOT NULL DEFAULT 'fixed' CHECK(stream_type IN ('fixed','adaptive'))",
    "variants_json TEXT",
    "active_profile TEXT",
    "variant_number INTEGER",
    "variant_total INTEGER",
    "variant_seconds REAL",
)

_PUBLIC_MEDIA = """
    SELECT id, version, title, profile, segment_seconds, duration, width, height, bitrate, segments,
           stream_type, variants_json
    FROM media
    WHERE status = 'publicado'
      AND length(id) = 32 AND id NOT GLOB '*[^0-9a-f]*'
      AND length(version) = 32 AND version NOT GLOB '*[^0-9a-f]*'
"""


class Catalog:
    def __init__(self, path):
        self.path = path
        self.lock = Lock()
        with self.connect() as db:
            mode = db.execute("PRAGMA journal_mode=DELETE").fetchone()[0]
            if mode != "delete":
                raise RuntimeError("Não foi possível ativar o journal de rollback do catálogo.")
            db.execute("BEGIN IMMEDIATE")
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version not in (0, SCHEMA_VERSION):
                raise RuntimeError("Versão do catálogo não suportada.")
            db.execute("""
                CREATE TABLE IF NOT EXISTS media (
                    id TEXT PRIMARY KEY, version TEXT NOT NULL,
                    title TEXT NOT NULL DEFAULT '', profile TEXT NOT NULL DEFAULT '',
                    segment_seconds INTEGER, status TEXT NOT NULL,
                    progress_seconds REAL, duration REAL, width INTEGER, height INTEGER,
                    bitrate INTEGER, bytes INTEGER, segments INTEGER, error TEXT,
                    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
                    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
                )
            """)
            if version == 0:
                for column in ABR_COLUMNS:
                    db.execute(f"ALTER TABLE media ADD COLUMN {column}")
                db.execute(f"PRAGMA user_version={SCHEMA_VERSION}")

    @contextmanager
    def connect(self):
        # Uma instância administra este catálogo. Serializa as operações curtas
        # do servidor e do trabalhador, inclusive o fechamento da conexão.
        with self.lock:
            db = sqlite3.connect(self.path, timeout=5)
            db.row_factory = sqlite3.Row
            try:
                with db:
                    yield db
            finally:
                db.close()

    def reserve(self, media_id, version, limit):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            count = db.execute("SELECT count(*) FROM media WHERE status IN "
                               "('recebido','aguardando','processando','publicando')").fetchone()[0]
            if count >= limit:
                return False
            db.execute("INSERT INTO media(id, version, status) VALUES(?, ?, 'recebido')",
                       (media_id, version))
            return True

    def get(self, media_id):
        with self.connect() as db:
            row = db.execute("SELECT * FROM media WHERE id=?", (media_id,)).fetchone()
        return dict(row) if row else None

    def list(self, include_internal=False):
        query = "SELECT * FROM media"
        if not include_internal:
            query += " WHERE status != 'removendo'"
        with self.connect() as db:
            rows = db.execute(query + " ORDER BY created_at DESC, rowid DESC").fetchall()
        return [dict(row) for row in rows]

    def public_page(self, after, limit):
        with self.connect() as db:
            rows = db.execute(
                _PUBLIC_MEDIA + " AND id > ? ORDER BY id LIMIT ?", (after, limit + 1)
            ).fetchall()
        return rows

    def public_item(self, media_id):
        with self.connect() as db:
            return db.execute(_PUBLIC_MEDIA + " AND id = ?", (media_id,)).fetchone()

    def update(self, media_id, **values):
        # Os nomes das colunas são definidos exclusivamente pelas chamadas internas.
        assignments = ", ".join(f"{column}=?" for column in values)
        with self.connect() as db:
            db.execute(f"UPDATE media SET {assignments}, "
                       "updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE id=?",
                       (*values.values(), media_id))

    def claim(self):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM media WHERE status='aguardando' "
                             "ORDER BY created_at, rowid LIMIT 1").fetchone()
            if row:
                db.execute("UPDATE media SET status='processando', "
                           "updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE id=?",
                           (row["id"],))
        return dict(row) if row else None

    def pending_transitions(self):
        with self.connect() as db:
            rows = db.execute("SELECT * FROM media WHERE status IN ('publicando','removendo') "
                              "ORDER BY rowid").fetchall()
        return [dict(row) for row in rows]

    def start_delete(self, media_id):
        with self.connect() as db:
            return db.execute("UPDATE media SET status='removendo' "
                              "WHERE id=? AND status IN ('publicado','falhou','removendo')",
                              (media_id,)).rowcount == 1

    def delete(self, media_id):
        with self.connect() as db:
            db.execute("DELETE FROM media WHERE id=?", (media_id,))

    def ping(self):
        with self.connect() as db:
            db.execute("SELECT id FROM media LIMIT 1").fetchone()
