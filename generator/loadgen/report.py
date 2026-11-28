
"""Resumo reprodutível a partir das tentativas e da janela medida."""
from collections import Counter
import csv
import json
import math
from pathlib import Path
from statistics import mean


def percentile(values, q):
    return sorted(values)[max(0, math.ceil(q * len(values)) - 1)] if values else None


def latency(values):
    return {"n": len(values), "mean": mean(values) if values else None,
            **{f"p{int(q*100)}": percentile(values, q) for q in (.5, .95, .99)}}


ELIGIBLE = {"HIT", "MISS", "EXPIRED", "REVALIDATED", "STALE", "UPDATING"}


def summarize(rows, window_ms, planned):
    media = [r for r in rows if r["phase"] == "demand" and r["requested"]]
    served = [r for r in media if r["status"] == 200 and not r["error"]]
    eligible = [r for r in served if r["cache_status"] in ELIGIBLE]
    hits = [r for r in eligible if r["cache_status"] == "HIT"]
    total_bytes = sum(r["bytes"] for r in served)
    eligible_bytes = sum(r["bytes"] for r in eligible)
    demand = len({r["demand_id"] for r in media})
    errors = sum(r["error"] is not None and not r["cancelled"] for r in media)
    return {
        "window_ms": window_ms, "planned_unique": planned, "requested_unique": demand,
        "unrequested_planned": planned-demand, "attempts": len(media), "successful_attempts": len(served),
        "retries": sum(r["attempt"] > 1 or r.get("route_retry", 0) for r in media), "failed_attempts": errors,
        "cancelled_attempts": sum(r["cancelled"] for r in media),
        "body_bps_success": latency([r["body_bps"] for r in served if r["body_bps"] is not None]),
        "total_bps_success": latency([r["total_bps"] for r in served if r["total_bps"] is not None]),
        "total_ms_success": latency([r["total_ms"] for r in served]),
        "first_body_ms_success": latency([r["first_body_ms"] for r in served if r["first_body_ms"] is not None]),
        "lateness_first_attempt_ms": latency([r["lateness_ms"] for r in media
                                              if r["attempt"] == 1 and r["lateness_ms"] is not None]),
        "eligible_cache_attempts": len(eligible), "eligible_cache_bytes": eligible_bytes,
        "cache_states": dict(Counter(r["cache_status"] or "unavailable" for r in media)),
        "request_hit_percent": len(hits)*100/len(eligible) if eligible else None,
        "byte_hit_percent": sum(r["bytes"] for r in hits)*100/eligible_bytes if eligible_bytes else None,
        "successful_bytes": total_bytes, "aggregate_bps": total_bytes*8000/window_ms if window_ms else None,
        "requests_per_second": len(media)*1000/window_ms if window_ms else None,
        "error_percent": errors*100/len(media) if media else None,
        "attempts_by_destination": dict(Counter(r["destination"] for r in media)),
    }


def dump(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def render(directory):
    dir = Path(directory)
    manifest = json.loads((dir/"manifest.json").read_text())
    rows = [json.loads(line) for line in (dir/"requests.jsonl").read_text().splitlines()]
    summary = summarize(rows, manifest["demand_window_ms"], manifest["planned_count"])
    dump(dir/"requests.json", rows)
    with (dir/"requests.csv").open("w", newline="", encoding="utf-8") as csv_file:
        if rows:
            writer = csv.DictWriter(csv_file, fieldnames=list(dict.fromkeys(key for row in rows for key in row)))
            writer.writeheader()
            writer.writerows(rows)
    dump(dir/"summary.json", summary)
    return summary
