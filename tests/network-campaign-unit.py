"""Regras congeladas para rede, navegador e correlação."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"scripts/network_campaign"))
from run import group, matrix, specification, treatment
from browser import reconcile
sys.path.insert(0, str(ROOT/"scripts"))
from experiment_network import NetworkRound


class Contract(unittest.TestCase):
    def test_nominal_equivalence_and_isolation(self):
        rows = matrix(5, 2, 3, 2, browser_static=True)
        self.assertEqual(len(rows), 70)
        main = [r for r in rows if r["experiment"] == "E01" and r["level"] != "access50"]
        self.assertEqual(len(main), 40)
        for row in main:
            schedule = row["scenario"]["network_plan"]
            destination = row["scenario"]["load"]["groups"][0]["destination"]
            self.assertEqual(destination, "origin" if row["condition"] == "A" else "edge-01")
            if schedule:
                self.assertEqual(schedule[0]["delay_ms"], 25)
                self.assertEqual(schedule[0]["link"], "client-origin" if destination == "origin" else "edge-01-origin")
        for row in (r for r in rows if r["experiment"] == "E05"):
            self.assertEqual(row["scenario"]["load"]["groups"], [])
            self.assertEqual(row["scenario"]["network_plan"][0]["rate_mbps"], 2)
        for row in (r for r in rows if r["experiment"] == "E06"):
            self.assertEqual(row["scenario"]["network_plan"][0]["link"], "client-"+row["degraded"])

    def test_route_rejects_mutating_treatments(self):
        rows = [group("directed", 1, "edge-01"), group("automatic", 3, "automatic", policy="round-robin")]
        for profile in (treatment("edge-01-origin", 36, delay=25), treatment("client-edge-01", 36, rate=2),
                        treatment("client-edge-01", 36, direction="reverse", delay=25)):
            with self.assertRaises(ValueError):
                specification("scope", "R", 1, rows, 40, [profile])

    def test_manual_confirmation_caps_duration_at_round_end(self):
        profile = treatment("client-edge-01", 12, direction="reverse", rate=4)
        backend = Mock()
        backend.apply.return_value = {"profile": profile, "interfaces": {}}
        job = Mock()
        job.id = "a"*24
        job.spec = {"network_plan": [], "load":{"global_limits":{"duration_s":20}}}
        with tempfile.TemporaryDirectory() as path:
            network = NetworkRound(backend, job, Path(path))
            network.epoch = {"monotonic_s": 100}
            times = [{"monotonic_s":108, "utc":"dispatched"}, {"monotonic_s":117, "utc":"confirmed"}]
            with patch.object(network, "event") as event, patch("experiment_network.stamp", side_effect=times):
                network.apply("manual-0", profile, "manual", times[0])
            self.assertEqual(network.current["expiry"], 120)
            self.assertEqual(event.call_args.kwargs["expires_monotonic_s"], 120)

    def test_cdp_without_matching_id_is_unconfirmed(self):
        with tempfile.TemporaryDirectory() as path:
            directory = Path(path)
            (directory/"r1").mkdir()
            uri = "/videos/" + "1"*32 + "/" + "2"*32 + "/720p/segment00000.ts"
            base = {"method": "GET", "url": "http://127.0.0.1:47181"+uri, "status": 200,
                    "finished": True, "utc_epoch_s": 17, "headers": {"content-length": "100", "x-cache-status": "HIT"}}
            rows = [{"id": "cdp-ok", **base, "headers": {**base["headers"], "x-request-id": "edge-ok"}},
                    {"id": "cdp-unmatched", **base},
                    {"id": "cdp-browser-cache", "from_cache_event": True, **base}]
            raw = directory/"chrome.jsonl"
            raw.write_text(json.dumps({"network": rows, "origin_ms": 16000})+"\n")
            (directory/"r1/edges.jsonl").write_text(json.dumps({"request_id": "edge-ok",
                              "body_bytes_sent": 100, "uri": uri, "status": 200})+"\n")
            data = reconcile(directory, raw)
            self.assertEqual(data["coverage"], 1/3)
            self.assertEqual(data["edge_status"], {"HIT": 1})
            self.assertEqual([r["edge_cache"] for r in data["rows"]], ["HIT", None, None])


if __name__ == "__main__":
    unittest.main()
