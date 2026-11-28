
"""Correlaciona os JSONs de sessão do Chrome com os logs HTTP do laboratório."""
from collections import Counter
import json
from pathlib import Path
import sys


def log_entries(path):
    for line in path.read_text().splitlines():
        index = line.find("{")
        if index < 0:
            continue
        try:
            row = json.loads(line[index:])
        except json.JSONDecodeError:
            continue
        if row.get("request_id"):
            yield row


work = Path(sys.argv[1])
index = {row["request_id"]: row for name in ("edge-logs.txt","origin-logs.txt")
         for row in log_entries(work/name)}
counts = Counter()
matched = []
summaries = []
session_names = {"stall", "switch-seek-pause", "error", "autoplay", "abr-estimate"}
for path in sorted(work.glob("*.json")):
    if path.stem not in session_names and not path.stem.endswith(("-fixed", "-adaptive")):
        continue
    session = json.loads(path.read_text())
    if "requests" not in session:
        continue
    summaries.append(dict(file=path.name, status=session["status"], summary=session["summary"]))
    for request in session["requests"]:
        if not (key := request["request_id"]):
            counts["indisponivel"] += 1
            continue
        row = index[key]
        assert row["status"] == request["status"] and row["uri"] == request["path"]
        if row.get("edge_id"):
            assert row["cache_status"] == request["cache_status"], request
        counts[row.get("edge_id","origin")] += 1
        matched.append({key:row[key] for key in ("request_id","uri","status","edge_id","cache_status") if key in row})
for source in ("origin","edge-01","edge-02"):
    assert counts[source] > 0
assert {"MISS","HIT"} <= {row.get("cache_status") for row in matched}
assert all(row.get("cache_status") != "BYPASS" for row in matched)
print(json.dumps({"counts":counts,"samples":matched, "sessions":summaries},ensure_ascii=False,indent=2))
