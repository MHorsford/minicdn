import errno
import io
import sqlite3
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from app.catalog import Catalog
from app.jobs import Jobs
from app.storage import exclusive_state


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        self.settings = SimpleNamespace(
            uploads=root / "uploads", staging=root / "staging", videos=root / "public" / "videos",
        )
        for path in vars(self.settings).values():
            path.mkdir(parents=True)
        self.catalog = Catalog(root / "catalog.sqlite3")
        self.jobs = Jobs(self.settings, self.catalog)
        self.private = self.settings.staging / "quarantine"
        self.media_id = "a" * 32
        self.version = "b" * 32

    def publication(self, media_id, version):
        directory = self.settings.videos / media_id / version
        directory.mkdir(parents=True)
        (directory / "index.m3u8").write_text(
            "#EXTM3U\n#EXT-X-PLAYLIST-TYPE:VOD\n#EXTINF:2,\nsegment00000.ts\n#EXT-X-ENDLIST\n",
            encoding="utf-8",
        )
        (directory / "segment00000.ts").write_bytes(b"segmento sintetico")
        return directory

    def register(self, status="publicado"):
        self.assertTrue(self.catalog.reserve(self.media_id, self.version, 4))
        self.catalog.update(self.media_id, status=status, width=640, height=360)

    def test_quarantines_orphan_id_and_unregistered_version(self):
        self.register("processando")
        valid = self.publication(self.media_id, self.version)
        extra = self.publication(self.media_id, "c" * 32)
        orphan = self.publication("d" * 32, self.version)

        self.jobs.recover()
        self.jobs.recover()

        self.assertTrue(valid.is_dir())
        self.assertFalse(extra.exists())
        self.assertFalse(orphan.parent.exists())
        self.assertEqual(self.catalog.get(self.media_id)["status"], "publicado")
        self.assertEqual([f.read_bytes() for f in self.private.rglob("segment00000.ts")],
                         [b"segmento sintetico"] * 2)

    def test_incomplete_publication_and_legacy_tombstone_need_no_rmtree(self):
        self.register()
        incomplete = self.publication(self.media_id, self.version)
        (incomplete / "index.m3u8").write_text("#EXTM3U\n", encoding="utf-8")
        legacy = self.settings.staging / f"deleted-{self.media_id}"
        legacy.mkdir()
        (legacy / "residuo").write_bytes(b"preservar")

        with patch("app.jobs.shutil.rmtree", side_effect=OSError("falha de limpeza")) as remove:
            self.jobs.recover()
            self.jobs.recover()
        remove.assert_not_called()

        self.assertFalse(incomplete.parent.exists())
        self.assertFalse(legacy.exists())
        self.assertEqual(self.catalog.get(self.media_id)["status"], "falhou")
        self.assertEqual(next(self.private.rglob("residuo")).read_bytes(), b"preservar")
        self.assertEqual(len(list(self.private.iterdir())), 2)

    def test_explicit_pending_delete_finishes(self):
        self.register()
        self.assertTrue(self.catalog.start_delete(self.media_id))
        pending = self.settings.staging / f"deleted-{self.media_id}"
        pending.mkdir()
        (pending / "residuo").write_bytes(b"exclusao confirmada")

        self.jobs.recover()

        self.assertFalse(pending.exists())
        self.assertFalse(self.private.exists())
        self.assertIsNone(self.catalog.get(self.media_id))

    def test_directory_in_place_of_manifest_is_quarantined(self):
        self.register()
        invalid = self.settings.videos / self.media_id / self.version
        (invalid / "index.m3u8").mkdir(parents=True)

        self.jobs.recover()

        self.assertFalse(invalid.exists())
        self.assertTrue(next(self.private.rglob("index.m3u8")).is_dir())
        self.assertEqual(self.catalog.get(self.media_id)["status"], "falhou")

    def test_transient_read_failure_preserves_publication_and_catalog(self):
        self.register()
        valid = self.publication(self.media_id, self.version)
        with patch("app.jobs.inspect_hls", side_effect=OSError(errno.EIO, "leitura temporariamente indisponível")):
            with self.assertRaises(OSError):
                self.jobs.recover()

        self.assertTrue(valid.is_dir())
        self.assertFalse(self.private.exists())
        self.assertEqual(self.catalog.get(self.media_id)["status"], "publicado")


    def prepared(self):
        self.register("publicando")
        target = self.publication(self.media_id, self.version)
        target.rename(self.settings.staging / self.media_id)
        (self.settings.uploads / f"{self.media_id}.mp4").write_bytes(b"entrada")
        return target

    def test_recover_durable_publication_before_rename(self):
        target = self.prepared()
        self.jobs.recover()
        with patch.object(self.catalog, "update", wraps=self.catalog.update) as update:
            self.jobs.recover()
        update.assert_not_called()
        self.assertTrue((target / "index.m3u8").is_file())
        self.assertEqual(self.catalog.get(self.media_id)["status"], "publicado")
        self.assertFalse((self.settings.uploads / f"{self.media_id}.mp4").exists())

    def test_retry_publication_after_rename_before_sql(self):
        target = self.prepared()
        with patch.object(self.catalog, "update", side_effect=sqlite3.OperationalError("falha injetada")):
            self.jobs.retry_transitions()
        self.assertTrue(target.is_dir())
        self.assertEqual(self.catalog.get(self.media_id)["status"], "publicando")
        self.jobs.retry_transitions()
        self.jobs.retry_transitions()
        self.assertEqual(self.catalog.get(self.media_id)["status"], "publicado")

    def test_retry_delete_before_rename(self):
        self.register()
        target = self.publication(self.media_id, self.version)
        with patch.object(Path, "rename", side_effect=OSError("antes de rename")):
            with self.assertRaises(OSError):
                self.jobs.remove(self.catalog.get(self.media_id))
        self.assertTrue(target.exists())
        self.assertEqual(self.catalog.get(self.media_id)["status"], "removendo")
        self.jobs.retry_transitions()
        self.assertFalse(target.exists())
        self.assertIsNone(self.catalog.get(self.media_id))

    def test_retry_delete_after_rename_before_cleanup(self):
        self.register()
        target = self.publication(self.media_id, self.version)
        with patch("app.jobs.shutil.rmtree", side_effect=OSError("após rename")):
            with self.assertRaises(OSError):
                self.jobs.remove(self.catalog.get(self.media_id))
        self.assertFalse(target.exists())
        tomb = self.settings.staging / f"deleted-{self.media_id}"
        self.assertTrue(tomb.is_dir())
        self.jobs.recover()
        self.jobs.recover()
        self.assertFalse(tomb.exists())
        self.assertIsNone(self.catalog.get(self.media_id))

    def test_retry_delete_after_unlink_before_sql(self):
        self.register()
        target = self.publication(self.media_id, self.version)
        with patch.object(self.catalog, "delete", side_effect=sqlite3.OperationalError("antes do commit")):
            with self.assertRaises(sqlite3.OperationalError):
                self.jobs.remove(self.catalog.get(self.media_id))
        self.assertFalse(target.exists())
        self.jobs.retry_transitions()
        self.jobs.retry_transitions()
        self.assertIsNone(self.catalog.get(self.media_id))

    def test_interrupted_input_and_orphan_stage_keep_bytes(self):
        self.register("processando")
        source = self.jobs.source(self.media_id)
        source.write_bytes(b"upload interrompido")
        staging = self.settings.staging / ("f" * 32)
        staging.mkdir()
        (staging / "segment00000.ts").write_bytes(b"segmento orphan")
        self.jobs.recover()
        self.jobs.recover()
        self.assertEqual(self.catalog.get(self.media_id)["status"], "falhou")
        kept_input, = (self.settings.uploads / "quarantine").iterdir()
        self.assertEqual(kept_input.read_bytes(), b"upload interrompido")
        kept_segment, = self.private.rglob("segment00000.ts")
        self.assertEqual(kept_segment.read_bytes(), b"segmento orphan")

    def test_unreferenced_segment_is_quarantined_inside_valid_version(self):
        self.register()
        valid = self.publication(self.media_id, self.version)
        extra = valid / "segment99999.ts"
        extra.write_bytes(b"somente orfao")
        self.jobs.recover()
        self.jobs.recover()
        self.assertFalse(extra.exists())
        self.assertTrue((valid / "segment00000.ts").exists())
        kept, = self.private.glob("extra-*")
        self.assertEqual(kept.read_bytes(), b"somente orfao")
        self.assertEqual(self.catalog.get(self.media_id)["status"], "publicado")

    def test_state_lock_excludes_backup_or_second_manager(self):
        state = self.settings.uploads.parent
        with exclusive_state(state):
            with self.assertRaises(RuntimeError):
                with exclusive_state(state):
                    self.fail("segundo escritor conseguiu abrir o estado")
        with exclusive_state(state):
            self.assertTrue((state / "manager.lock").is_file())

    def test_existing_wal_catalog_converts_without_losing_rows(self):
        self.register()
        with sqlite3.connect(self.catalog.path, isolation_level=None) as db:
            self.assertEqual(db.execute("PRAGMA journal_mode=WAL").fetchone()[0], "wal")
        db.close()
        reopened = Catalog(self.catalog.path)
        self.assertEqual(reopened.get(self.media_id)["status"], "publicado")
        with reopened.connect() as db:
            self.assertEqual(db.execute("PRAGMA journal_mode").fetchone()[0], "delete")

    def test_short_write_rejects_the_upload(self):
        from fastapi import HTTPException
        from app.uploads import UploadParts

        class ShortWrite(io.BytesIO):
            def write(self, buffer):
                return super().write(buffer[:-1])

        settings = SimpleNamespace(max_upload=20, min_free=0, uploads=self.settings.uploads)
        parts = UploadParts(ShortWrite(), settings)
        parts.name = "file"
        with self.assertRaises(HTTPException) as stopped:
            parts.part_data(b"abcd", 0, 4)
        self.assertEqual(stopped.exception.status_code, 507)


if __name__ == "__main__":
    unittest.main()
