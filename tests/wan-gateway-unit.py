"""Gates locais de admissão antes da validação remota."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
from hashlib import sha256
from json import loads
import sys
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
from experiment import Runner
from wan_gateway import ATTEMPTS, BUDGET, MARGIN, Ledger, PublicHTTPS, atomic, origin_host, window_limits


class Guard(unittest.TestCase):
    def test_unarmed_and_durable(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            ledger = Ledger(root)
            self.assertIsNone(ledger.admit())
            now = time.time()
            atomic(root/"lease.json", {"id":"test", "opened":now, "deadline":now+720})
            reserved = ledger.admit()
            self.assertGreater(reserved, 0)
            self.assertIsNone(Ledger(root).admit())  # Crash antes da baixa bloqueia esta janela.
            ledger.finish(reserved, 512, 200)
            loaded = Ledger(root).status()
            self.assertEqual(loaded["attempts"], 1)
            self.assertEqual(loaded["bytes"], 512+MARGIN)
            ledger.state["attempts"] = ATTEMPTS
            ledger.state["next"] = 0
            self.assertIsNone(ledger.admit())
            ledger.state.update(attempts=1, bytes=BUDGET)
            self.assertIsNone(ledger.admit())

    def test_sealed_window_rejects_even_with_quota_remaining(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            now = time.time()
            atomic(root/"lease.json", {"id":"test", "opened":now, "deadline":now+900,
                                       "limits":{"attempts":80, "mib":160, "seconds":900}})
            ledger = Ledger(root)
            reserved = ledger.admit()
            ledger.finish(reserved, 512, 200)
            before = dict(ledger.status())
            self.assertEqual(before["limits"]["attempts"], 80)
            atomic(root/"sealed.json", {"run_id":"test"})
            self.assertIsNone(ledger.admit())
            self.assertEqual(ledger.status()["attempts"], before["attempts"])
            self.assertEqual(ledger.status()["bytes"], before["bytes"])

    def test_editable_window_has_upper_bounds(self):
        self.assertEqual(window_limits({"attempts":100, "mib":200, "seconds":900})["attempts"], 100)
        for values in ({"attempts":121, "mib":200, "seconds":900},
                       {"attempts":100, "mib":241, "seconds":900},
                       {"attempts":100, "mib":200, "seconds":1501}):
            with self.assertRaises(ValueError):
                window_limits(values)

    def test_player_prepares_and_verifies_all_representations(self):
        root_path = "/videos/" + "a"*32 + "/" + "b"*32 + "/"
        contents = {"master.m3u8": b"#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=300000\n360p/index.m3u8\n"
                                  b"#EXT-X-STREAM-INF:BANDWIDTH=600000\n480p/index.m3u8\n"}
        for quality in ("360p", "480p"):
            contents[quality + "/index.m3u8"] = (b"#EXTM3U\n#EXT-X-PLAYLIST-TYPE:VOD\n"
                b"#EXTINF:8,\nsegment00000.ts\n#EXTINF:8,\nsegment00001.ts\n"
                b"#EXTINF:8,\nsegment00002.ts\n#EXT-X-ENDLIST\n")
            for index in range(3):
                contents[f"{quality}/segment{index:05d}.ts"] = bytes(f"{quality}-{index}", "ascii")
        warmed = set()

        def local_http(port, path, method="GET", digest=None, **kwargs):
            self.assertEqual(port, 47181)
            name = path.removeprefix(root_path)
            if method == "HEAD":
                self.assertIn(name, warmed)
                return 200, {"x-cache-status":"HIT"}, b"", 0
            self.assertNotIn(name, warmed)
            warmed.add(name)
            body = contents[name]
            if digest:
                digest.update(body)
            return 200, {"x-cache-status":"MISS"}, b"" if digest else body, len(body)

        class Job:
            spec = {"browser_plan":{"media_id":"a"*32, "version":"b"*32,
                                    "quality":"480p", "edge":"edge-01", "play_seconds":8}}
            @staticmethod
            def check():
                pass

        with TemporaryDirectory() as tmp, patch("experiment.http_get", side_effect=local_http) as io:
            job = Job()
            job.update = Mock()
            Runner.prepare_player(Mock(wan=False), job, Path(tmp))
            self.assertEqual(job.update.call_args.kwargs["preparation"]["stage"], "verified")
            rows = loads((Path(tmp)/"warm.json").read_text())
            self.assertEqual(warmed, contents.keys())
            self.assertEqual(io.call_count, len(contents)*2)
            self.assertEqual(sum(row["phase"] == "warm-verify" for row in rows), len(contents))
            for row in rows:
                self.assertEqual(row["sha256"], sha256(contents[row["path"].removeprefix(root_path)]).hexdigest())

        warmed.clear()
        exhausted = Mock(wan=True)
        exhausted.wan_status.return_value = {"attempts":47,"attempt_limit":48,
            "bytes":0,"byte_limit":120*1024**2, "deadline":time.time()+90}
        with TemporaryDirectory() as tmp, patch("experiment.http_get", side_effect=local_http):
            with self.assertRaisesRegex(RuntimeError, "confirmaram 9 objetos"):
                Runner.prepare_player(exhausted, job, Path(tmp))
            self.assertEqual(warmed, {"master.m3u8", "360p/index.m3u8", "480p/index.m3u8"})

    def test_exact_https_authority(self):
        self.assertEqual(origin_host("https://origin.example.org"),"origin.example.org")
        for value in ("http://origin.example.org","https://u@x.com","https://x.com/path","https://x.com:444"):
            with self.assertRaises(ValueError):
                origin_host(value)

    def test_resolver_has_deadline_and_excludes_private_addresses(self):
        origin = PublicHTTPS("origin.example.org")
        origin.deadline = time.monotonic() + 1
        with patch("wan_gateway.socket.getaddrinfo",
                   return_value=[(0, 0, 0, "", ("127.0.0.1", 443))]):
            with self.assertRaisesRegex(OSError, "DNS fora"):
                origin.resolve()
        origin.resolver.join(timeout=1)
        origin.deadline = time.monotonic() + .03
        def unavailable(*unused):
            time.sleep(.15)
            raise OSError("DNS de teste indisponível.")

        with patch("wan_gateway.socket.getaddrinfo", side_effect=unavailable):
            with self.assertRaisesRegex(TimeoutError, "Prazo da resolução"):
                origin.resolve()
            with self.assertRaisesRegex(TimeoutError, "anterior"):
                origin.resolve()
            origin.resolver.join(timeout=1)


if __name__ == "__main__":
    unittest.main()
