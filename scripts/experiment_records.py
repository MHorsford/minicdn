"""Evidências e correlação de demanda com logs reais."""
from collections import Counter
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import re

from lab.contract import read_json, write_json

MEDIA = re.compile(r"/videos/[a-f0-9]{32}/[a-f0-9]{32}/(?:(?:360p|480p|720p)/)?(?:index\.m3u8|master\.m3u8|segment[0-9]{5}\.ts)")


def utc():
    return datetime.now(timezone.utc).isoformat()


def fingerprint(obj):
    return sha256(json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def placement_key(load):
    """Identifica a atribuição planejada dos grupos sem alterar a identidade da demanda."""
    return fingerprint({row["id"]: row["destination"] for row in load["groups"]})


def ndjson(file):
    if not file.exists():
        return []
    rows = []
    with file.open() as data:
        for line in data:
            try:
                rows.append(json.loads(line))
            except ValueError:
                continue
    return rows


def corpus(trace, public, check):
    selected = {}
    for client in trace:
        for obj in client["objects"]:
            check()
            path = obj["path"]
            if not MEDIA.fullmatch(path):
                raise ValueError("Objeto fora do corpus canônico.")
            if path not in selected:
                file = public / path.lstrip("/")
                if file.resolve() != file or not file.is_file() or file.stat().st_size > 16 * 1024**2:
                    raise ValueError("Corpus incompleto ou fora dos limites.")
                with file.open("rb") as stream:
                    digest = sha256()
                    while chunk := stream.read(65536):
                        check()
                        digest.update(chunk)
                selected[path] = {"sha256": digest.hexdigest(), "bytes": file.stat().st_size}
            if obj.get("expected_sha") and selected[path]["sha256"] != obj["expected_sha"]:
                raise ValueError("Playlist diverge da versão resolvida pelo motor.")
    return selected


def server_logs(docker, since, directory):
    for name, services in (("origin", ("wan" if getattr(docker, "wan", None) else "origin",)), ("edges", ("edge1", "edge2"))):
        output = docker.dc("logs", "--since", since, "--no-log-prefix", "--no-color", *services).stdout
        with (directory / (name + ".jsonl")).open("w") as file:
            for line in output.splitlines():
                if not line.startswith("{"):
                    continue
                try:
                    row = json.loads(line)
                    if MEDIA.fullmatch(row["uri"]):
                        row.pop("remote_addr", None)
                        file.write(json.dumps(row, ensure_ascii=False) + "\n")
                except (KeyError, TypeError, ValueError):
                    continue


# Margem entre relógios do navegador Windows e Edge WSL/Docker.
# Não amplia a janela de demanda do Runner nem substitui o pareamento por ID.
BROWSER_EDGE_CLOCK_TOLERANCE_S = 0.250


def reconcile_browser(directory, sessions, edges, bounds, excluded):
    browser_ids = Counter(entry[0] for session in sessions for entry in session.get("requests", []))
    edge_ids = Counter(row["request_id"] for row in edges)
    edge_by_id = {row["request_id"]: row for row in edges}
    matches = []
    for session in sessions:
        for rid, path, status, size, stamp, elapsed, transport in session.get("requests", []):
            row = edge_by_id.get(rid, {})
            evidence = {"session_id": session["session_id"], "edge": session.get("source_id"),
                        "request_id": rid, "path": path, "status": status, "bytes": size,
                        "started_utc": stamp, "duration_ms": elapsed, "browser_transport": transport}
            try:
                started = datetime.fromisoformat(stamp).timestamp()
            except ValueError:
                started = None
            logged = row.get("timestamp_utc_epoch")
            evidence["clock_tolerance_ms"] = BROWSER_EDGE_CLOCK_TOLERANCE_S * 1000
            if started is not None and logged is not None:
                evidence["edge_logged_epoch_s"] = logged
                evidence["edge_minus_browser_end_ms"] = (logged - started) * 1000 - elapsed
            if rid in excluded or browser_ids[rid] != 1 or edge_ids[rid] > 1:
                reason = "ambiguous_id"
            elif not row:
                reason = "missing_edge_log"
            elif (not MEDIA.fullmatch(path) or row.get("method") != "GET" or row.get("uri") != path
                  or row.get("status") != status or row.get("body_bytes_sent") != size
                  or row.get("edge_id") != evidence["edge"]):
                reason = "request_mismatch"
            elif (started is None or logged is None or not bounds[0] <= started <= bounds[1]
                  or not bounds[0] <= logged <= bounds[1]
                  or not started - BROWSER_EDGE_CLOCK_TOLERANCE_S <= logged <=
                         started + elapsed / 1000 + BROWSER_EDGE_CLOCK_TOLERANCE_S):
                reason = "outside_request_window"
            else:
                reason = None
                evidence.update(cache_status=row.get("cache_status"), edge_logged_epoch_s=logged)
            matches.append({**evidence, "matched": reason is None, "reason": reason})
    write_json(directory / "browser-requests.json", matches)
    return matches


def attribution(directory, spec, models, browser_sessions=(), browser_window=None):
    trace = read_json(directory / "trace.json", [])
    events = read_json(directory / "events.json", [])
    requests = ndjson(directory / "requests.jsonl")
    warm = read_json(directory / "warm.json", [])
    origin, edges = (ndjson(directory / (kind + ".jsonl")) for kind in ("origin", "edges"))
    prerun = {row["request_id"] for row in (*ndjson(directory / "planning" / "requests.jsonl"), *requests)
              if row.get("phase") == "preflight" and row.get("request_id")}
    preparations = {row["request_id"] for row in warm if row.get("request_id")}
    demand_rows = [row for row in requests if row.get("phase") == "demand" and row.get("requested")]
    demand = set()
    edge_rows = {row["request_id"]: row for row in edges}
    origin_rows = {row["request_id"]: row for row in origin}
    check = {}
    for row in demand_rows:
        if row["status"] == 200 and not row["error"]:
            expected = models.get(row["path"])
            if expected is not None and expected["sha256"] != row["sha256"]:
                raise ValueError("Integridade divergente na resposta de demanda.")
            outcome = (origin_rows if row["destination"] == "origin" else edge_rows).get(row["request_id"])
            if outcome and outcome["uri"] == row["path"] and outcome["body_bytes_sent"] == row["bytes"]:
                demand.add(row["request_id"])
            check.setdefault((row["destination"], row["path"]), []).append(row["cache_status"])
    states = [cache for seq in check.values() for cache in seq]
    verifies = {"A": None, "B": all(item == "DISABLED" for item in states),
                "C": all(items.count("MISS") == 1 and set(items) <= {"MISS", "HIT"} for items in check.values()),
                "D": all(item == "HIT" for item in states), "R": all(item == "HIT" for item in states)}[spec["condition"]]
    start = next((row["timestamp_utc"] for row in events if row["action"] == "demand_start"), None)
    finish = next((row["timestamp_utc"] for row in events if row["action"] == "finish"), None)
    bounds = tuple(datetime.fromisoformat(value).timestamp() for value in (start, finish)) if start and finish else None

    browser_correlation = None
    if browser_window:
        start, duration, stopped = browser_window
        beginning = datetime.fromisoformat(start)
        ending = min(beginning + timedelta(seconds=duration), datetime.fromisoformat(stopped))
        finish = ending.isoformat()
        bounds = beginning.timestamp(), ending.timestamp()
        browser = reconcile_browser(directory, browser_sessions, edges, bounds, preparations | prerun)
        matched = [row for row in browser if row["matched"]]
        demand.update(row["request_id"] for row in matched)
        browser_correlation = {"candidates": len(browser), "matched": len(matched),
                               "eligible": sum(row.get("eligible_requests", len(row.get("requests", [])))
                                               for row in browser_sessions),
                               "unmatched": len(browser) - len(matched),
                               "hits": sum(row["cache_status"] == "HIT" for row in matched)}

    def partition(rows):
        found = Counter()
        for row in rows:
            identifiers = {row["request_id"], row.get("via_edge_request_id")}
            point = float(row.get("timestamp_utc") or row.get("timestamp_utc_epoch"))
            label = ("demand" if identifiers & demand else "warm" if identifiers & preparations else
                     "preflight" if identifiers & prerun else
                     "unmatched" if bounds and bounds[0] <= point <= bounds[1] else "outside")
            found[(label, "requests")] += 1
            found[(label, "bytes")] += row["body_bytes_sent"]
        return {label: {field: found[(label, field)] for field in ("requests", "bytes")}
                for label in ("demand", "warm", "preflight", "unmatched", "outside")}

    orig_counts, edge_counts = partition(origin), partition(edges)
    summary = read_json(directory / "summary.json", {})
    load = spec["load"]
    comparable_demand = {"trace": trace, "corpus": models, "seed": load["seed"],
                         "limits": load["global_limits"], "destination_limits": load.get("destinations", {}),
                         "timeout": load.get("timeout_s", 4), "retries": load.get("retries", 0),
                         "retry_delay": load.get("retry_delay_s", .25)}
    network = read_json(directory / "network.json")
    verified = (not spec.get("network_plan") if network is None else
                network["complete"] and network.get("baseline_verified") and not network["manual_override"])
    treatment = ("baseline" if network is None else network["effective_treatment"]) if verified else None
    # A identidade do protocolo não congela o tempo real de trocas.
    # A comparação estrita aceita baseline ou uma fila estática durante toda a demanda.
    stable = treatment == "baseline"
    if treatment and not stable and len(network["applied"]) == 1 and bounds:
        applied = network["applied"][0]
        restore = next((event for event in network["events"] if event["event"] == "restored"), None)
        stable = bool(restore and applied["source"] == "initial" and
                      datetime.fromisoformat(applied["confirmed"]["utc"]).timestamp() <= bounds[0] and
                      datetime.fromisoformat(restore["started"]["utc"]).timestamp() >= bounds[1])
    compare_key = fingerprint({**comparable_demand, "network_effective": treatment}) if stable else None
    upstream_expected = {row["request_id"] for row in edges
                         if row["request_id"] in demand and row.get("upstream_status")}
    upstream_logged = {row.get("via_edge_request_id") for row in origin}
    clean = (spec["mode"] == "scientific" and orig_counts["preflight"]["requests"] > 0
             and upstream_expected <= upstream_logged and len(demand) == len(demand_rows)
             and bool(demand) and len(demand) == summary.get("planned_unique")
             and orig_counts["unmatched"]["requests"] == 0 and edge_counts["unmatched"]["requests"] == 0)
    result = {"observation": "https_gateway" if spec.get("environment") == "wan" else "origin",
              "demand_start_utc": start, "demand_end_utc": finish, "origin": orig_counts, "edges": edge_counts,
              "cache_observed_expected": verifies if check else None,
              "comparison_key": compare_key if clean else None,
              "demand_key": fingerprint(comparable_demand) if clean else None,
              "network_effective": treatment,
              "network_verified": verified,
              "network_steady_for_demand": stable,
              "network_requested_fingerprint": network["requested_fingerprint"] if network else fingerprint([]),
              "network_effective_fingerprint": network["effective_fingerprint"] if network else None,
              "placement_key": placement_key(load) if clean else None,
              "upstream_responses_expected": len(upstream_expected),
              "upstream_responses_reconciled": len(upstream_expected & upstream_logged),
              "note": "IDs correlacionam demanda, aquecimento e preparação. Diagnósticos usam rota separada. "
                      "Offload fica indisponível com logs sem atribuição, tentativas falhas ou trace incompleto."}
    if browser_correlation is not None:
        result["browser_correlation"] = browser_correlation
    write_json(directory / "attribution.json", result)
    return result


def offload(baseline, current):
    if (not baseline or any(row.get("observation") == "https_gateway" for row in (baseline, current))
            or not current.get("comparison_key") or baseline.get("comparison_key") != current["comparison_key"]
            or any(row.get("network_effective", "baseline") != "baseline" for row in (baseline, current))):
        return None
    start = baseline["origin"]["demand"]
    end = current["origin"]["demand"]
    return {field: 100 * (1 - end[field] / start[field]) if start[field] else None
            for field in ("requests", "bytes")}
