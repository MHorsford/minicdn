"""Executa o navegador local e cruza identificadores com os logs da rodada."""
from collections import Counter
from datetime import datetime
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from urllib.parse import urlsplit

from experiment_records import ndjson
from lab.contract import read_json

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def play(run_id, item, evidence):
    node = shutil.which("node.exe")
    chrome = Path("/mnt/c/Program Files/Google/Chrome/Application/chrome.exe")
    temp = os.environ.get("EXPERIMENT_BROWSER_TMP")
    if not node or not chrome.is_file() or not temp:
        return "Chrome, Node ou EXPERIMENT_BROWSER_TMP indisponível."

    def win(path):
        return subprocess.check_output(["wslpath", "-w", str(path)], text=True, timeout=12).strip()

    folder = Path(tempfile.mkdtemp(dir=temp, prefix="minicdn-053-node-"))
    shutil.copy(ROOT / "tests/experiment-browser.cjs", folder)
    shutil.copy(HERE / "player.cjs", folder)
    env = {**os.environ, "EXPERIMENT_CHROME": win(chrome),
           "WSLENV": ":".join(filter(None, (os.getenv("WSLENV"), "EXPERIMENT_CHROME")))}
    version = "00000000000000000000000000000053"
    with (evidence / (run_id + ".chrome.jsonl")).open("w") as output, (
            evidence / (run_id + ".chrome.txt")).open("w") as errors:
        try:
            result = subprocess.run([node, win(folder / "player.cjs"), run_id, item["level"], version],
                                    stdin=subprocess.DEVNULL, stdout=output, stderr=errors, env=env,
                                    timeout=322, check=False)
        except subprocess.TimeoutExpired:
            return "Timeout externo do Chrome."
    return None if result.returncode == 0 else f"Chrome encerrou com código {result.returncode}."


def reconcile(path_run, raw):
    data = next(iter(ndjson(raw)), {})
    part = path_run / "r1"
    session = data.get("session") or {}
    stats = session.get("summary") or {}
    edge = {entry["request_id"]: entry for entry in ndjson(part / "edges.jsonl")}
    upstream = {entry.get("via_edge_request_id"): entry for entry in ndjson(part / "origin.jsonl")}
    player = session.get("requests", [])
    results = []
    eligible = matched = body_bytes = 0
    timing = Counter()
    delivered = Counter()
    for entry in data.get("network", []):
        if (entry.get("status") != 200 or not entry.get("finished") or entry.get("error")
                or entry.get("redirect") or entry["method"] != "GET"):
            continue
        eligible += 1
        headers = entry.get("headers", {})
        reqid = headers.get("x-request-id")
        log = edge.get(reqid, {})
        upstream_log = upstream.get(reqid)
        path = urlsplit(entry["url"]).path
        cached = any(entry.get(prop) for prop in ("from_cache_event", "from_disk", "from_service_worker", "from_prefetch"))
        header_size = headers.get("content-length")
        size = int(header_size) if header_size and header_size.isdecimal() else None
        body_bytes += size or 0
        ready = (not cached and size is not None and log.get("body_bytes_sent") == size and
                 log.get("uri") == path and str(log.get("status")) == str(entry["status"]))
        if ready:
            matched += 1
            delivered[headers.get("x-cache-status", "unknown")] += 1
        same_rt = [r for r in data.get("resources", []) if r["name"] == entry["url"]]
        request_rel = entry["utc_epoch_s"] * 1000 - data["origin_ms"]
        rt = min(same_rt, key=lambda r: abs(r["startTime"] - request_rel), default={})
        comparable = rt and abs(rt["startTime"] - request_rel) < 100
        if comparable and rt.get("transferSize", 0) > 0 and rt.get("encodedBodySize", 0) > 0:
            timing["positive_late"] += 1
        else:
            timing["missing_or_opaque_late"] += 1
        first = entry.get("cdp_first_body_s")
        finished = entry.get("cdp_end_s")
        duration = finished - first if first is not None and finished is not None else None
        goodput = size * 8 / duration if ready and duration and duration > 0 and entry.get("payload_bytes") == size else None
        results.append({"path": path, "request_id": reqid, "cdp_id": entry["id"], "matched": ready,
                        "cache_browser": cached, "bytes": size, "status": entry["status"],
                        "edge_cache": headers.get("x-cache-status") if ready else None,
                        "upstream_request_id": upstream_log.get("request_id") if upstream_log else None,
                        "utc": entry["utc_epoch_s"], "monotonic_end_s": entry.get("cdp_end_s"),
                        "monotonic_begin_s": entry.get("cdp_start_s"),
                        "cdp_body_goodput_bps": goodput, "rt": rt if comparable else None})
    epoch = data.get("experiment") or {}
    player_start = next((row["utc"] for row in session.get("events", []) if row["type"] == "start"), None)
    offset = None
    if player_start and epoch.get("utc"):
        offset = (datetime.fromisoformat(player_start) - datetime.fromisoformat(epoch["utc"])).total_seconds()
    observations = stats.get("cache_statistics") or {}
    portal_confirmed = sum(row.get("transport") == "network" for row in player)
    quality_seconds = Counter()
    samples = session.get("series", [])
    for left, right in zip(samples, samples[1:]):
        elapsed = (right["offset_ms"] - left["offset_ms"]) / 1000
        if left.get("profile") and 0 < elapsed <= 1.5:
            quality_seconds[left["profile"]] += elapsed
    browser_bytes = data.get("bytes", 0)
    valid = bool(stats.get("first_frame_ms") is not None and len(results) > 5 and offset is not None
                 and 0 <= offset < 10 and browser_bytes <= 128 * 1024**2
                 and session.get("status") in {"ended", "stopped"} and not any(r["cache_browser"] for r in results))
    return {"valid": valid, "coverage": matched/eligible if eligible else 0, "eligible": eligible,
            "matched": matched, "body_bytes": max(body_bytes, browser_bytes), "metrics": stats,
            "native_ended": data.get("nativeEnded"), "player_started_after_demand_s": offset,
            "resource_timing_late": timing, "portal_confirmed": portal_confirmed, "portal_delivery": observations,
            "edge_status": delivered, "observed_window_seconds_by_quality": quality_seconds, "rows": results, "raw_network_objects": len(data.get("network", []))}
