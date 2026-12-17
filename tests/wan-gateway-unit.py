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
from lab.contract import command, scenario, write_json
from lab.netem_profile import validate_profile
from experiment_quick import Quick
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

    def test_prepared_plan_keeps_identity_and_checks_local_hits(self):
        asset = {"media_id":"a"*32, "version":"b"*32, "edge":"edge-01", "play_seconds":8}
        key = "c"*24
        spec = {"schema_version":2, "environment":"wan", "condition":"D", "mode":"exploratory",
                "browser":True, "browser_plan":{**asset,"quality":"480p"}, "prepared_id":key,
                "load":{"schema_version":1, "name":"prepare", "seed":46, "groups":[],
                        "global_limits":{"clients":1, "connections":1, "rps":1, "mib":16, "duration_s":18}}}
        clean, _ = scenario(spec)
        with self.assertRaises(ValueError):
            scenario({**spec,"prepare_only":True})
        with self.assertRaises(ValueError):
            scenario({**spec,"prepared_id":"../" + key})
        with TemporaryDirectory() as temp:
            root = Path(temp)
            write_json(root/"workspace.json", {"version":1, "project":"minicdn-experiment-1234567890", "wan_origin":"https://origin.example.org"})
            runner = Runner(root)
            job = Mock(root=root)
            job.spec = clean
            history = runner.public/"runs"/key
            (history/"r1").mkdir(parents=True)
            current = root/"replay"
            current.mkdir()
            body = b"fixture"
            obj = {"path":f'/videos/{asset["media_id"]}/{asset["version"]}/480p/segment00000.ts',
                   "edge":"edge-01","phase":"warm","bytes":len(body),"sha256":sha256(body).hexdigest()}
            write_json(history/"r1"/"warm.json",[obj,{**obj,"phase":"warm-verify","bytes":0}])
            write_json(history/"state.json", {"state":"completed","prepared_id":key})
            preparation = Mock(id=key, root=history)
            preparation.spec = spec
            runner.remember_preparation(preparation)
            entry = runner.require_prepared(clean)
            with self.assertRaisesRegex(ValueError, "incompatível"):
                runner.require_prepared({**clean, "browser_plan":{**asset,"edge":"edge-02","quality":"auto"}})

            def cached(*unused, digest, **kwargs):
                digest.update(body)
                return 200, {"x-cache-status":"HIT","x-request-id":"local"}, b"", len(body)

            with patch("experiment.http_get", side_effect=cached) as request:
                runner.reuse_player(job, current, entry)
                self.assertEqual(request.call_count, 1)
                self.assertEqual(loads((current/"warm.json").read_text())[0]["phase"], "reuse-verify")
            with patch("experiment.http_get", return_value=(429, {}, b"", 0)):
                with self.assertRaisesRegex(RuntimeError, "ausente ou alterado"):
                    runner.reuse_player(job, current, entry)
            self.assertFalse(runner.available_prepared())

    def test_two_cache_reads_require_one_object_and_budget(self):
        sample = {"media_id":"a"*32, "version":"b"*32, "edge":"edge-01","profile":"720p"}
        spec = {"schema_version":2, "environment":"local", "condition":"C", "mode":"exploratory",
                "object_demo":sample, "load":{"schema_version":1, "name":"cache", "seed":46, "groups":[],
                    "global_limits":{"clients":1, "connections":1, "rps":1, "mib":1, "duration_s":30}}}
        clean, budget = scenario(spec)
        self.assertEqual(budget["request_attempts"], 2)
        for value in ({**sample,"profile":"../"}, {**sample,"edge":"origin"}):
            with self.assertRaises(ValueError):
                scenario({**spec,"object_demo":value})
        statuses = iter(["MISS","HIT"])
        bodies = iter([b"same",b"same"])
        paths = []
        def fetch(port, uri, *, digest, first_byte, **unused):
            self.assertEqual(port, 47181)
            paths.append(uri)
            first_byte()
            body = next(bodies)
            digest.update(body)
            return 200, {"x-cache-status":next(statuses)}, b"", len(body)

        with TemporaryDirectory() as temp, patch("experiment.http_get", side_effect=fetch):
            job = Mock(state={"budget":budget})
            job.spec = clean
            Runner.demonstrate_object(Mock(wan=False, wan_status=lambda:None), job, Path(temp))
            rows = loads((Path(temp)/"requests.json").read_text())
            self.assertEqual(paths, [paths[0],paths[0]])
            self.assertEqual([row["cache_status"] for row in rows], ["MISS","HIT"])
            self.assertEqual(len({row["sha256"] for row in rows}), 1)

    def test_quick_rate_supports_fractional_bandwidth_and_session_release(self):
        profile = {"schema_version":1,"link":"client-edge-01","direction":"reverse",
                   "delay_ms":0,"jitter_ms":0,"distribution":"uniform","loss_pct":0,"rate_mbps":1.5,
                   "queue_packets":1000,"duration_s":180,"offset_s":0,"seed":None}
        operation = {"op":"quick-network", "payload":{"tool":"abr","session":"a"*32,"profile":profile}}
        self.assertEqual(command(operation), operation)
        parsed = validate_profile(profile)
        self.assertEqual(parsed.netem()[-2:], ["rate","1500kbit"])
        self.assertTrue(parsed.verify_options({"limit":1000,"rate":{"rate":187500}}))
        runner = Mock(wan="https://origin.example.org", capabilities={"baseline_verified":True})
        runner.netem.reset.return_value = {"restored":True}
        quick = Quick(runner)
        quick.apply(operation["payload"])
        with self.assertRaisesRegex(ValueError, "interface|bridge"):
            quick.apply({**operation["payload"], "profile":{**profile,"link":"client-origin"}})
        quick.restore("lat")
        quick.restore("all","b"*32,release=True)
        runner.netem.reset.assert_not_called()
        quick.restore("all","a"*32,release=True)
        self.assertIsNone(quick.network)
        runner.netem.reset.assert_called_once()
        events = list(quick.network_events)
        self.assertEqual([event["type"] for event in events], ["network_applied", "network_restored"])
        self.assertTrue(all(event["profile"] == profile for event in events))
        self.assertTrue(all(event["session_id"] == "a"*32 for event in events))
        self.assertLessEqual(events[0]["utc"], events[1]["utc"])
        self.assertNotEqual(events[0]["id"], events[1]["id"])

    def test_quick_clients_require_accounted_wan_and_share_existing_window(self):
        asset = {"media_id":"a"*32,"version":"b"*32,"profile":"fixed"}
        payload = {"destination":"edge-01","policy":"adaptive","asset":asset}
        runner = Mock(wan="https://origin.example.org", inventory={"edge_path":"https-direct"})
        runner.wan_status.return_value = {"sealed":False, "open":True, "attempts":0, "attempt_limit":12, "bytes":0, "byte_limit":32*1024**2}
        self.assertEqual(command({"op":"quick-clients","payload":{**payload,"count":8}})["payload"]["count"], 8)
        with self.assertRaises(ValueError):
            command({"op":"quick-clients","payload":{**payload,"count":9}})
        with TemporaryDirectory() as tmp, patch("experiment_quick.quick_wan_limits",
            return_value={"attempts":12,"mib":32,"window_s":60,"clients":2,"duration_s":20}):
            runner.root = Path(tmp)
            wan = runner.root/"wan"
            wan.mkdir()
            quick = Quick(runner)
            runner.docker.metered = True
            with self.assertRaisesRegex(ValueError, "HTTPS"):
                quick.set_clients({**payload,"count":1})
            runner.pipe.call.assert_not_called()
            runner.docker.metered = False
            runner.pipe.call.return_value = {"status":"preparing","finalized":False}
            quick.set_clients({**payload,"count":2})
            engine = quick.engine
            self.assertEqual(loads(quick.admission.read_text())["run_id"], engine)
            self.assertEqual(loads(quick.journal.read_text())["run_id"], engine)
            self.assertTrue(runner.pipe.call.call_args.kwargs["payload"]["wan_quick"])
            opened = (wan/"lease.json").read_text()
            with self.assertRaisesRegex(ValueError, "até 2"):
                quick.set_clients({**payload,"count":3})
            result = quick.set_clients({**payload,"count":1})
            self.assertEqual(result["target"],1)
            self.assertEqual([row.args[0] for row in runner.pipe.call.call_args_list], ["start"])
            runner.pipe.call.side_effect = [{"status":"running","groups":{"quick":{"configured":2}}},
                                           {"status":"running","groups":{"quick":{"configured":1}}}]
            quick.tick()
            runner.pipe.call.side_effect = None
            self.assertEqual(quick.clients["groups"]["quick"]["configured"],1)
            self.assertEqual(quick.engine,engine)
            self.assertEqual((wan/"lease.json").read_text(), opened)
            runner.pipe.call.return_value = {"finalized":True}
            quick.stop_clients()
            self.assertFalse(quick.admission.exists())
            self.assertFalse(quick.journal.exists())
            self.assertEqual([row.args[0] for row in runner.pipe.call.call_args_list], ["start","status","resize","cancel"])

    def test_quick_ceiling_rechecks_expected_run(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            now = time.time()
            atomic(root/"lease.json", {"id":"test","opened":now,"deadline":now+720})
            ledger = Ledger(root)
            self.assertIsNone(ledger.admit(quick=True))
            admission = {"run_id":"one","expires":now+30,"attempts":1,"mib":1}
            atomic(root/"quick-active.json", admission)
            ledger.status()["next"] = time.monotonic()+1
            atomic(root/"quick-active.json", {**admission,"run_id":"two"})
            self.assertIsNone(ledger.admit(quick=True, expected_run="one"))
            self.assertEqual(ledger.status()["attempts"], 0)
            with patch("wan_gateway.time.sleep", side_effect=AssertionError("quick nao deve esperar INTERVAL")):
                reserved = ledger.admit(quick=True, expected_run="two")
            self.assertEqual(reserved, 1024**2-MARGIN)
            ledger.finish(reserved, 512, 200, quick=True)
            self.assertIsNone(ledger.admit(quick=True))
            self.assertEqual(ledger.status()["attempts"], 1)

    def test_quick_concurrent_reservations_and_scientific_isolation(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            now = time.time()
            atomic(root/"lease.json", {"id":"quick", "opened":now, "deadline":now+720,
                "limits":{"attempts":120,"mib":96,"seconds":720}})
            atomic(root/"quick-active.json", {"run_id":"one", "expires":now+120,
                "attempts":120,"mib":96})
            ledger = Ledger(root)
            with patch("wan_gateway.time.sleep", side_effect=AssertionError("quick nao deve esperar INTERVAL")):
                reservations = [ledger.admit(quick=True, expected_run="one") for _ in range(4)]
            self.assertTrue(all(reservations))
            self.assertEqual(ledger.quick_inflight, 4)
            self.assertEqual(ledger.status()["attempts"], 4)
            self.assertIsNone(ledger.admit())
            self.assertIsNone(Ledger(root).status())
            for reserved in reservations[:-1]:
                ledger.finish(reserved, 512, 200, quick=True)
                self.assertTrue(ledger.state["pending"])
            ledger.finish(reservations[-1], 512, 200, quick=True)
            self.assertFalse(ledger.state["pending"])
            self.assertEqual(ledger.state["bytes"], 4*(512+MARGIN))
            self.assertEqual(ledger.quick_inflight, 0)
            self.assertEqual(Ledger(root).status()["attempts"], 4)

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
