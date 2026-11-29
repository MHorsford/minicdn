"""Reconcilia a amostra do cliente com os registros dos dois servidores."""
from collections import defaultdict
import json
from pathlib import Path
from statistics import median
import sys


def group(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def ms(rows, field):
    values = [float(row[field]) * 1000 for row in rows if row[field] not in ("", "-")]
    return median(values) if values else None


def analyze(directory):
    probe = json.loads((directory / "requests.json").read_text())
    origin = group(directory / "origin.jsonl")
    direct = {row["request_id"]: row for row in origin}
    proxied = {row["via_edge"]: row for row in origin if row["via_edge"] != "-"}
    profiles = defaultdict(list)
    for sample in probe["rows"]:
        profiles[sample["target"], sample["phase"]].append(sample)
    summary = {}
    for (target, phase), rows in profiles.items():
        client_ids = {row["request_id"] for row in rows}
        upstream = direct if phase == "A" else proxied
        matched = [upstream[key] for key in client_ids if key in upstream]
        first = {row["connection"]: row for row in sorted(matched, key=lambda r: -r["connection_requests"])}
        assert len(matched) == (0 if phase == "D" else len(rows))
        assert all(row["sni"] == "origin" and row["host"] == "origin" for row in matched)
        edge = [] if phase == "A" else [row for row in group(directory / (target+".jsonl"))
                                        if row["request_id"] in client_ids]
        assert phase == "A" or len(edge) == len(rows)
        summary[target+"-"+phase] = dict(
            objects=len(rows), bytes=sum(row["bytes"] for row in rows),
            client_header_median_ms=median(row["header_ms"] for row in rows),
            client_body_median_ms=median(row["body_ms"] for row in rows),
            client_total_median_ms=median(row["total_ms"] for row in rows),
            edge_request_median_ms=ms(edge, "request_time_s"),
            upstream_connect_median_ms=ms(edge, "upstream_connect_time_s"),
            upstream_header_median_ms=ms(edge, "upstream_header_time_s"),
            upstream_response_median_ms=ms(edge, "upstream_response_time_s"),
            origin_requests=len(matched), origin_connections=len(first),
            origin_full_tls=sum(row["tls_reused"] == "." for row in first.values()),
            origin_resumed_tls=sum(row["tls_reused"] == "r" for row in first.values()),
            origin_protocols=sorted({row["protocol"] for row in matched}),
        )
    guards = probe["guards"]
    assert len([row for row in guards["lock"] if row["request_id"] in proxied]) == 1
    assert proxied[guards["revalidated"]["request_id"]]["status"] == 304
    return summary


if __name__ == "__main__":
    print(json.dumps(analyze(Path(sys.argv[1])), indent=2))
