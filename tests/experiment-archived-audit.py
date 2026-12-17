"""Recalcula pilotos 04.6 em cópia temporária, a partir de dados brutos versionados."""
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory

from experiment_records import attribution, offload
from lab.contract import read_json
from loadgen.report import summarize


def audit_pilots(root):
    results = {}
    baseline = None
    for letter in "ABCD":
        folder = root / letter
        round_dir = folder / "r1"
        with TemporaryDirectory(prefix="minicdn-attribution-") as tmp:
            copied = Path(tmp) / "round"
            shutil.copytree(round_dir, copied)
            old = read_json(round_dir / "attribution.json")
            fresh = attribution(copied, read_json(folder / "scenario.json"), read_json(round_dir / "corpus.json"))
            assert all(fresh[k] == v for k, v in old.items()), letter
            summary = read_json(round_dir / "summary.json")
            rows = [json.loads(line) for line in (round_dir / "requests.jsonl").read_text().splitlines()]
            assert summarize(rows, summary["window_ms"], summary["planned_unique"]) == summary
            if letter == "A":
                baseline = fresh
            assert baseline["comparison_key"] == fresh["comparison_key"]
            resources = read_json(folder / "resources.json")
            engine = read_json(round_dir / "resources.json")
            results[letter] = {
                "trace_key": fresh["comparison_key"], "placement_key": fresh["placement_key"],
                "demand": fresh["origin"]["demand"], "warm": fresh["origin"]["warm"],
                "offload": offload(baseline, fresh), "eligible_cache": summary["eligible_cache_attempts"],
                "request_hit_percent": summary["request_hit_percent"], "byte_hit_percent": summary["byte_hit_percent"],
                "resource_samples": len(resources["samples"]), "generator_resource_samples": len(engine),
                "generator_max_loop_lag_ms": max((row["loop_lag_ms"] for row in engine
                                                   if row["loop_lag_ms"] is not None), default=None),
            }
    assert results["B"]["placement_key"] != results["C"]["placement_key"] == results["D"]["placement_key"]
    return results


if __name__ == "__main__":
    print(json.dumps(audit_pilots(Path(sys.argv[1])), indent=2))
