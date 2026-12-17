"""Regressões locais do checkpoint de cache e da agenda W2."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from experiment import Runner  # Configura o caminho dos módulos do Runner.
from experiment_w2 import Demand, Preparation
from lab.contract import read_json, scenario

MEDIA = "a" * 32
VERSION = "b" * 32
MASTER = "#EXTM3U\n" + "".join(
    f"#EXT-X-STREAM-INF:BANDWIDTH=1000\n{q}/index.m3u8\n" for q in ("360p", "480p", "720p"))
PLAYLIST = "#EXTM3U\n#EXT-X-PLAYLIST-TYPE:VOD\n" + "".join(
    f"#EXTINF:2,\nsegment{i:05}.ts\n" for i in range(50)) + "#EXT-X-ENDLIST\n"


def spec(condition):
    prepare = condition == "prepare"
    limited = condition in ("B", "C", "D", "F")
    concurrent = condition in ("C", "D")
    return {"schema_version":2, "environment":"wan", "condition":"D", "mode":"exploratory",
            "w2":condition, "browser":True, "prepare_only":prepare,
            **({} if prepare else {"prepared_id":"1"*24}),
            "browser_plan":{"media_id":MEDIA,"version":VERSION,"edge":"edge-01",
                            "play_seconds":72,"quality":"720p" if condition in ("E","F") else "auto"},
            "network_plan":[{"schema_version":1,"link":"client-edge-01","direction":"reverse",
                "delay_ms":0,"jitter_ms":0,"loss_pct":0,"distribution":"uniform","seed":None,
                "rate_mbps":3.5,"queue_packets":1000,"duration_s":110,"offset_s":0}] if limited else [],
            "load":{"schema_version":1,"name":"guia-abr-w2","seed":46,"timeout_s":10,"retries":0,"groups":[],
                    "global_limits":{"duration_s":110,"clients":2 if concurrent else 1,
                        "connections":2 if concurrent else 1,"rps":10 if concurrent else 1,"mib":64}}}


class W2(unittest.TestCase):
    def test_presets_enforce_fixed_quality_reverse_queue_and_no_retries(self):
        for name in ("prepare", "A", "B", "C", "D", "E", "F"):
            scenario(spec(name))
        for change in ("retries", "direction", "quality"):
            raw = spec("D")
            if change == "retries":
                raw["load"]["retries"] = 1
            elif change == "direction":
                raw["network_plan"][0]["direction"] = "forward"
            else:
                raw["browser_plan"]["quality"] = "360p"
            with self.assertRaises(ValueError):
                scenario(raw)
        raw = spec("A")
        raw.pop("w2")
        with self.assertRaises(ValueError):
            scenario(raw)

    def test_fractional_checkpoint_reuses_zone_and_recovers_missing_object(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/"wan").mkdir()
            seal = root/"wan/sealed.json"
            cache = {}
            meter = {"attempts":0}
            upstream = []
            local_verifications = []
            def get(port, path, *, method="GET", digest=None, **kwargs):
                self.assertEqual(kwargs["request_headers"], {"Origin":"test"})
                if not seal.exists():
                    self.assertEqual(method, "GET")
                    self.assertNotIn(path, cache)
                    meter["attempts"] += 1
                    self.assertLessEqual(meter["attempts"], 65)
                    upstream.append(path)
                    cache[path] = (MASTER.encode() if path.endswith("/master.m3u8") else
                        PLAYLIST.encode() if path.endswith(".m3u8") else path.encode())
                    status = "MISS"
                elif path in cache:
                    status = "HIT"
                    local_verifications.append((method,path))
                else:
                    return 412, {}, b"", 0
                body = cache[path] if method == "GET" else b""
                if digest is not None:
                    digest.update(body)
                headers = {"x-cache-status": status, "x-request-id": "a"*32, "content-length": str(len(cache[path]))}
                return 200, headers, body, len(body)
            def status():
                return dict(meter, open=meter["attempts"]<65, seconds_left=200, byte_limit=64*1024**2, bytes=100)
            runner = SimpleNamespace(root=root, w2_file=root/"recipe.json", player_cache_headers=lambda:{"Origin":"test"},
                seal_wan=lambda *_:seal.touch(), wan_status=status)
            job = SimpleNamespace(spec=spec("prepare"),check=Mock(),update=Mock(),log=Mock())
            recipe = {"zone":"lab_example_1","objects":{},"windows":[{"gets":[]}]}
            with patch("experiment_w2.http_get", get):
                self.assertFalse(Preparation(runner,job,root,recipe).run())
                self.assertEqual(len(upstream),65)
                recipe = read_json(runner.w2_file)
                expired = next(path for path in cache if path.endswith(".ts"))
                del cache[expired]
                for i in range(2):
                    meter["attempts"] = 0
                    recipe["windows"].append({"gets":[]})
                    ready = Preparation(runner,job,root,recipe).run()
                    self.assertEqual(ready, i == 1)
                    recipe = read_json(runner.w2_file)
            self.assertTrue(seal.exists())
            self.assertEqual(recipe["zone"],"lab_example_1")
            self.assertEqual(recipe["planned"],130)
            self.assertEqual(len(upstream),131)
            self.assertEqual(upstream.count(expired),2)
            self.assertEqual(len([path for method,path in local_verifications if method=="HEAD"]),130)

    def test_timed_virtuals_and_seal_guard(self):
        with TemporaryDirectory() as tmp:
            job = SimpleNamespace(id="a"*24,spec=spec("D"),update=Mock(),log=Mock())
            pipe = Mock()
            pipe.call.return_value = {"status":"running","groups":{"w2":{"active":2}}}
            runner = SimpleNamespace(netem=Mock(),pipe=pipe,wan_status=Mock(return_value={"sealed":True}),
                                     player_cache_headers=lambda:{"Origin":"http://127.0.0.1:8090"})
            runner.netem.verify.return_value = {"profile":job.spec["network_plan"][0]}
            demand = Demand(runner,job,Path(tmp),{"id":"1"*24})
            demand.start()
            demand.playing = 100
            for instant in (114.9,115.1,139.9,140.1):
                with patch("experiment_w2.time.monotonic", return_value=instant):
                    demand.step()
            calls = [call.args[0] for call in pipe.call.call_args_list]
            self.assertEqual([op for op in calls if op != "status"],["start","add","stop"])
            self.assertEqual(next(call.kwargs["payload"]["destination"] for call in pipe.call.call_args_list
                                  if call.args == ("add",)), "edge-01")
            runner.wan_status.return_value = {"sealed":False}
            with self.assertRaises(RuntimeError):
                demand.step()


if __name__ == "__main__":
    unittest.main()
