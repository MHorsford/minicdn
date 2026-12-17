"""Exercita transições ABR em árvores descartáveis, com falhas nas fronteiras."""
import errno
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from app.adaptive import (MASTER_HEADER, eligible_profiles, format_stream, inspect_adaptive,
                          inspect_variant, transcode_adaptive)
from app.catalog import Catalog
from app.jobs import Jobs
from app.transcoder import MediaError, ffmpeg_command


class AdaptiveRecoveryTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        self.settings = SimpleNamespace(uploads=root / "uploads", staging=root / "staging",
                                        videos=root / "public", threads=1, min_free=0,
                                        max_duration=60, process_timeout=45)
        for name in ("uploads", "staging", "videos"):
            getattr(self.settings, name).mkdir()
        self.media_id, self.version = "a" * 32, "b" * 32
        self.catalog = Catalog(root / "state.sqlite3")
        self.jobs = Jobs(self.settings, self.catalog)
        assert self.catalog.reserve(self.media_id, self.version, 4)
        self.catalog.update(self.media_id, stream_type="adaptive", profile="720p", segment_seconds=2,
                            status="processando")
        self.stage = self.settings.staging / self.media_id
        self.stage.mkdir()
        self.target = self.settings.videos / self.media_id / self.version

    def commit_intent(self):
        manifest = MASTER_HEADER
        for profile, width, height in (("360p", 640, 360), ("480p", 852, 480)):
            child = self.stage / profile
            child.mkdir()
            (child / "index.m3u8").write_text(
                "#EXTM3U\n#EXT-X-PLAYLIST-TYPE:VOD\n#EXT-X-INDEPENDENT-SEGMENTS\n"
                "#EXT-X-TARGETDURATION:2\n#EXTINF:2,\nsegment00000.ts\n#EXT-X-ENDLIST\n")
            (child / "segment00000.ts").write_bytes(b"test bytes")
            measured, _, _ = inspect_variant(self.stage, profile)
            manifest += format_stream({**measured, "width": width, "height": height, "codecs": "avc1.64001e"})
        (self.stage / "master.m3u8").write_text(manifest)
        meta, _ = inspect_adaptive(self.stage)
        self.catalog.update(self.media_id, status="publicando", **meta)

    def row(self):
        return self.catalog.get(self.media_id)

    def test_profile_capping_and_all_segment_options(self):
        self.assertEqual(eligible_profiles(800, 450, "720p"), ["360p", "480p"])
        self.assertEqual(eligible_profiles(1280, 720, "480p"), ["360p", "480p"])
        with self.assertRaisesRegex(MediaError, "duas resoluções"):
            eligible_profiles(640, 360, "720p")
        for seconds in (2, 4, 6, 10):
            command = ffmpeg_command("input", self.stage, {"profile": "480p", "segment_seconds": seconds},
                                     self.settings, adaptive=True)
            self.assertEqual(command[command.index("-hls_time") + 1], str(seconds))
            self.assertEqual(command[command.index("-g") + 1], str(30 * seconds))
            self.assertEqual(command[command.index("-threads:v") + 1], "1")

    def test_incomplete_layout_never_public(self):
        (self.stage / "master.m3u8").write_text(MASTER_HEADER)
        self.jobs.recover()
        self.jobs.recover()
        self.assertFalse(self.target.exists())
        self.assertEqual(self.row()["status"], "falhou")
        self.assertIsNone(self.catalog.public_item(self.media_id))
        self.assertTrue(list(self.settings.staging.glob("quarantine/*/master.m3u8")))

    def test_rename_and_sql_discontinuities_then_idempotent_recovery(self):
        self.commit_intent()
        with patch.object(Path, "rename", side_effect=OSError(errno.ENOSPC, "injetado")):
            with self.assertRaises(OSError):
                self.jobs.finish_publication(self.row())
        self.assertTrue(self.stage.is_dir())
        self.assertFalse(self.target.exists())
        self.assertIsNone(self.catalog.public_item(self.media_id))
        with patch.object(self.catalog, "update", side_effect=sqlite3.OperationalError("injetado")):
            with self.assertRaises(sqlite3.OperationalError):
                self.jobs.finish_publication(self.row())
        self.assertTrue((self.target / "master.m3u8").is_file())
        self.assertIsNone(self.catalog.public_item(self.media_id))
        extra = self.target / "360p/segment00001.ts"
        extra.write_bytes(b"orphan")
        self.jobs.recover()
        self.jobs.recover()
        self.assertEqual(self.row()["status"], "publicado")
        self.assertFalse(extra.exists())
        extras = list(self.settings.staging.glob("quarantine/extra-abr-*"))
        self.assertEqual([item.read_bytes() for item in extras], [b"orphan"])
        self.assertTrue(self.jobs.remove(self.row()))
        self.assertFalse(self.target.parent.exists())
        self.assertIsNone(self.row())

    def test_changed_or_missing_child_quarantines_complete_tree(self):
        self.commit_intent()
        self.assertTrue(self.jobs.finish_publication(self.row()))
        (self.target / "480p/segment00000.ts").unlink()
        self.jobs.recover()
        self.jobs.recover()
        self.assertEqual(self.row()["status"], "falhou")
        self.assertFalse(self.target.exists())
        files = list(self.settings.staging.glob("quarantine/public-*/360p/segment00000.ts"))
        self.assertEqual([item.read_bytes() for item in files], [b"test bytes"])

    def test_six_and_ten_second_boundaries(self):
        fixture = os.environ.get("ABR_BOUNDARY_FIXTURE")
        if not fixture:
            self.skipTest("ABR_BOUNDARY_FIXTURE exige um MP4 sintético de pelo menos 10 s")
        for length in (6, 10):
            with self.subTest(seconds=length):
                stage = self.settings.staging / str(length)
                stage.mkdir()
                meta = transcode_adaptive(Path(fixture), stage, {"profile": "480p", "segment_seconds": length},
                                          self.settings, self.jobs.stop, lambda **_: None)
                measured, durations, _ = inspect_variant(stage, "480p")
                self.assertEqual(len(durations), 2)
                self.assertAlmostEqual(durations[0], length, delta=1/30)
                self.assertEqual(meta["segments"], 4)
                self.assertEqual(measured["segment_count"], 2)
                print(f"B02 corte efetivo de {length} s: {durations}")

    def test_real_encoder_enospc(self):
        source = os.environ.get("ABR_FAILURE_FIXTURE")
        root = Path("/probe")
        if not source or not root.is_mount():
            self.skipTest("Exige fixture sintética e tmpfs dedicada em /probe")
        self.settings.staging = root / "stage"
        self.settings.videos = root / "public"
        for folder in (self.settings.staging, self.settings.videos):
            folder.mkdir()
        fill = root / "fill"
        real_popen = subprocess.Popen
        shutil.copyfile(source, self.jobs.source(self.media_id))
        seen = []

        def launch(command, *args, **kwargs):
            if command[0] == "ffmpeg":
                profile = Path(command[-1]).parent.name
                seen.append(profile)
                if profile == "480p":
                    with fill.open("wb", buffering=0) as dest:
                        while True:
                            try:
                                dest.write(b"\0" * 65536)
                            except OSError as error:
                                self.assertEqual(error.errno, errno.ENOSPC)
                                break
            return real_popen(command, *args, **kwargs)

        try:
            with patch("app.transcoder.subprocess.Popen", side_effect=launch):
                self.jobs.process(self.row())
        finally:
            fill.unlink(missing_ok=True)
        self.jobs.recover()
        self.assertEqual(seen, ["360p", "480p"])
        self.assertIsNone(self.catalog.public_item(self.media_id))
        self.assertEqual(self.row()["status"], "falhou")
        message = self.row()["error"]
        # O muxer pode sair sem propagar o errno. Nesse caso a validação estrutural rejeita a saída.
        self.assertTrue("disco sem espaço" in message or "manifesto HLS" in message, message)
        self.assertFalse(list(self.settings.videos.iterdir()))
        print(f"B04 ENOSPC real no FFmpeg da segunda representação, sem publicação: {message}")

    def test_stop_and_enospc_during_a_real_job(self):
        source = os.environ.get("ABR_FAILURE_FIXTURE")
        if not source:
            self.skipTest("ABR_FAILURE_FIXTURE exibe falha real em FFmpeg com mídia sintética")
        shutil.copyfile(source, self.jobs.source(self.media_id))
        self.stage.rmdir()
        real_popen = subprocess.Popen
        real_usage = shutil.disk_usage
        starts = []
        children = []
        failure = os.environ.get("ABR_FAILURE_MODE", "kill")

        def launch(command, *args, **kwargs):
            if command[0] != "ffmpeg":
                return real_popen(command, *args, **kwargs)
            assert all(child.poll() is not None for child in children)
            process = real_popen(command, *args, **kwargs)
            children.append(process)
            starts.append(Path(command[-1]).parent.name)
            if starts[-1] == "480p" and failure == "kill":
                process.kill()
            return process

        def space(path):
            if len(starts) == 2 and failure == "disk":
                return SimpleNamespace(free=0)
            return real_usage(path)

        self.settings.min_free = 1
        with patch("app.transcoder.subprocess.Popen", side_effect=launch), \
             patch("app.transcoder.shutil.disk_usage", side_effect=space):
            self.jobs.process(self.row())
        self.jobs.recover()
        self.assertEqual(starts, ["360p", "480p"])
        self.assertTrue(all(child.poll() is not None for child in children))
        self.assertEqual(self.row()["status"], "falhou")
        self.assertIn("FFmpeg interrompido" if failure == "kill" else "espaço em disco", self.row()["error"])
        self.assertIsNone(self.catalog.public_item(self.media_id))
        self.assertFalse(self.target.exists())
        report = {"cenário": failure, "sequência_observada": starts, "pids_finalizados": len(children),
                  "estado": self.row()["status"], "erro": self.row()["error"]}
        print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    unittest.main()
