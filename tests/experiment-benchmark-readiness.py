"""Verifica a distribuição de B e duas rodadas, sem repetir a matriz."""
import json
from pathlib import Path
import sys

from experiment_pilot import call, spec, submit, terminal


def main():
    out = Path(sys.argv[2])
    doc = spec("B")
    doc["repetitions"] = 2
    destinations = {group["id"]: group["destination"] for group in doc["load"]["groups"]}
    normalized = call("/api/lab/scenario", doc)["scenario"]
    assert {group["id"]: group["destination"] for group in normalized["load"]["groups"]} == destinations
    invalid = spec("B")
    invalid["load"]["groups"][0]["destination"] = "origin"
    call("/api/lab/scenario", invalid, code=422)
    invalid = spec("B")
    invalid["repetitions"] = 4
    call("/api/lab/scenario", invalid, code=422)
    invalid = spec("C")
    invalid["load"]["groups"][0]["destination"] = "automatic"
    call("/api/lab/scenario", invalid, code=422)
    result = terminal(submit(normalized))
    out.write_text(json.dumps(result, indent=2) + "\n")
    assert result["state"] == "completed", result
    assert result["cache_restored"]
    assert len(result["rounds"]) == 2
    for item in result["rounds"]:
        assert set(item["summary"]["attempts_by_destination"]) == {"edge-01","edge-02"}
        assert item["attribution"]["cache_observed_expected"]
        assert item["attribution"]["upstream_responses_reconciled"] > 0
    for key in ("comparison_key", "placement_key"):
        assert result["rounds"][0]["attribution"][key]
        assert result["rounds"][0]["attribution"][key] == result["rounds"][1]["attribution"][key]


if __name__ == "__main__":
    main()
