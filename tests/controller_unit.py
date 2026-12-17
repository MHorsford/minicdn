"""Políticas e robustez determinísticas sobre dados sintéticos."""
import json
from pathlib import Path
import tempfile
import time
import unittest

from controller.core import Controller, EdgeState, Unavailable
from controller.models import Metrics, OpenSession, Reassign, Transfer
from controller.monitor import EdgeLog
from controller.policies import pick
from controller.settings import NODES, Settings


def state(latency, n, flows=None, failure=None):
    return {"latency_ms": latency, "sessions": n, "flows": flows or {}, "failure_ratio": failure}


class ControllerTests(unittest.TestCase):
    def test_policies_and_ties(self):
        cfg = Settings()
        raw = {"edge-01": state(25, 8, {"480p/HIT/2^18": [2_000_000, 4]}, .5),
               "edge-02": state(15, 1, {"480p/HIT/2^18": [8_000_000, 3]}, 0)}
        for policy in ("least-latency", "least-load", "adaptive"):
            self.assertEqual(pick(policy, raw, cfg, 0, 45, 1)[0], "edge-02")
        result = pick("adaptive", raw, cfg, 0, 45, 1)[1]
        self.assertEqual(result["costs"]["edge-01"], {"L": .25, "C": 8 / 12, "T": .8, "E": .5})
        self.assertEqual(result["weights_applied"], cfg.weights)
        self.assertEqual(pick("round-robin", raw, cfg, 0, 45, 1)[0], "edge-01")
        self.assertEqual(pick("round-robin", raw, cfg, 1, 45, 1)[0], "edge-02")
        self.assertEqual(pick("random", raw, cfg, 1, 45, 11)[0], pick("random", raw, cfg, 1, 45, 11)[0])
        self.assertEqual(pick("manual", {"edge-01": raw["edge-01"]}, cfg, 0, 45, 1)[0], "edge-01")

    def test_missing_metrics_use_common_costs(self):
        raw = {"edge-01": state(4, 2, {"a": [500_000, 9]}), "edge-02": state(None, 0)}
        edge, decision = pick("adaptive", raw, Settings(), 0, 45, 1)
        self.assertEqual(edge, "edge-02")
        self.assertEqual(decision["weights_applied"], {"C": 1.0})
        self.assertIsNone(decision["costs"]["edge-02"]["L"])
        self.assertEqual(pick("least-latency", raw, Settings(), 0, 45, 1)[0], "edge-01")

    def test_health_and_expiry(self):
        core = Controller(Settings())
        record = {"ok": True}
        for edge in NODES:
            core.update_edge(edge, record, record, None, 1)
            core.update_edge(edge, record, record, None, 3)
        mid, version = "a" * 32, "b" * 32
        core.catalogue = {(mid, version): (f"/videos/{mid}/{version}/index.m3u8", {"fixed"})}
        core.catalogue_at = 3
        req = OpenSession(run_id="policy-unit", media_id=mid, version=version, profile="fixed")
        route = core.reserve("browser", req, 4)
        self.assertEqual(core.counts(route["edge_id"]), {"reserved": 1})
        with self.assertRaises(Unavailable):
            core.reserve("browser", req, 14)
        core.expire(24)
        self.assertEqual(core.sessions[route["session_id"]].state, "expired")
        self.assertEqual(core.node_health("edge-01", 14)[0]["state"], "unknown")

    def test_metrics_across_batches_and_duplicate_ids(self):
        cfg = Settings()
        core = Controller(cfg)
        mid, version = "a" * 32, "b" * 32
        for edge in NODES:
            for now in (1, 3):
                core.update_edge(edge, {"ok": True}, {"ok": True}, None, now)
        core.catalogue = {(mid, version): (f"/videos/{mid}/{version}/index.m3u8", {"fixed"})}
        core.catalogue_at = 3
        route = core.reserve("generator", OpenSession(run_id="metrics-unit", media_id=mid,
                             version=version, profile="fixed"), 4)
        session = core.sessions[route["session_id"]]
        sample = Transfer(decision_id=route["decision_id"], request_id="c" * 32, outcome="ok", status=200)
        for now in (4.1, 4.2, 5.3):
            core.record(session, Metrics(samples=[sample]), now)
        self.assertEqual(core.observers(route["edge_id"], "generator", 5.4)["transfer_n"], 1)

    def test_failover_from_correlated_upstream_error(self):
        core = Controller(Settings())
        for edge in NODES:
            for now in (1, 3):
                core.update_edge(edge, {"ok": True}, {"ok": True}, None, now)
        mid, version = "a"*32, "b"*32
        manifest = f"/videos/{mid}/{version}/index.m3u8"
        core.catalogue = {(mid, version): (manifest, {"fixed"})}
        core.catalogue_at = 3
        route = core.reserve("browser", OpenSession(run_id="failed-manifest", media_id=mid,
                             version=version, profile="fixed", policy="round-robin"), 4)
        lease = core.sessions[route["session_id"]]
        failed_id = "c"*32
        request = Reassign(decision_id=route["decision_id"], failed_request_id=failed_id)
        log = core.logs[route["edge_id"]]
        with self.assertRaisesRegex(ValueError, "ainda não confirmada"):
            core.failover(lease, request, 4)
        log.delivery_failures[failed_id] = (time.time(), manifest.replace(mid, "d"*32))
        with self.assertRaisesRegex(ValueError, "ainda não confirmada"):
            core.failover(lease, request, 4)
        observed = {"timestamp_utc_epoch": time.time(), "edge_id": route["edge_id"],
                    "request_id": failed_id, "status": 502, "uri": manifest,
                    "body_bytes_sent": 0, "request_time_s": .2, "method": "GET"}
        log.record(json.dumps(observed), time.time(), 10)
        self.assertNotEqual(core.failover(lease, request, 4)["edge_id"], route["edge_id"])

    def test_counter_reset_and_unknown(self):
        state = EdgeState()
        state.update_counters((2, 100, 0, 1, 1), 1)
        state.update_counters((2, 110, 0, 1, 1), 3)
        self.assertEqual(state.rps, 5)
        state.update_counters((1, 1, 0, 1, 0), 5)
        self.assertIsNone(state.rps)
        self.assertEqual(state.resets, 1)

    def test_log_rotation_deduplication_and_invalid(self):
        now = time.time()
        row = {"timestamp_utc_epoch": now-.1, "edge_id": "edge-01", "request_id": "a"*32,
               "uri": "/videos/"+"1"*32+"/"+"2"*32+"/segment00000.ts", "status": 200,
               "body_bytes_sent": 2357, "request_time_s": .02, "method": "GET", "cache_status": "HIT"}
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "access"
            reader = EdgeLog(file, "edge-01")
            file.write_text(json.dumps(row) + "\n{\n")
            reader.read(now, 10)
            file.rename(file.with_suffix(".0"))
            file.write_text(json.dumps(row) + "\n")
            reader.read(now, 10)
            log = reader.snapshot(now, 10)
            self.assertEqual((log["n"], log["duplicates"], log["invalid"], log["hit_ratio"]), (1, 1, 1, 1))
            self.assertEqual(reader.snapshot(now+11, 10)["n"], 0)


unittest.main(verbosity=2)
