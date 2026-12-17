"""Estatísticas por execução, comparações pareadas e figuras da 05.3."""
import argparse
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
from statistics import mean, median, quantiles, stdev


def read(path, default=None):
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else default


def lines(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()] if path.is_file() else []


def table(path, rows):
    fields = list(dict.fromkeys(key for row in rows for key in row))
    with path.open("w", newline="", encoding="utf-8") as output:
        if fields:
            writer = csv.DictWriter(output, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows)


def profile_key(row):
    return (row["experiment"], row["condition"], row["level"], row["clients"])


def playback_waits(session):
    """Espera corroborada por evento do HLS.js, conservando censura."""
    intervals = []
    pending = None
    started = False
    for event in session.get("events", []):
        kind = event["type"]
        when = event["offset_ms"]
        if kind == "first_playing":
            started = True
        elif started and kind == "waiting" and pending is None:
            pending = {"start_ms": when, "hls_confirmed": False}
        elif (pending is not None and kind == "hls_error"
              and event.get("detail") == "bufferStalledError" and not event.get("fatal")):
            pending["hls_confirmed"] = True
        elif kind in {"playing", "ended", "stopped", "error", "paused", "seeking"} and pending is not None:
            duration = when-pending["start_ms"]
            if pending["hls_confirmed"] and duration >= 300 and kind not in {"paused", "seeking"}:
                intervals.append({**pending, "end_ms": when, "duration_ms": duration,
                                  "right_censored": kind != "playing"})
            pending = None
    return intervals


def retrieve(workspace, evidence):
    rows, traces, mixes, qoe, decisions, per_state = [], [], [], [], [], []
    for index in lines(evidence/"index.jsonl"):
        run = index["run_id"]
        root = workspace/"public/runs"/run
        part = root/"r1"
        network = read(part/"network.json", {})
        summary = read(part/"summary.json") or {}
        at = read(part/"attribution.json") or {}
        demand = [r for r in lines(part/"requests.jsonl") if r.get("phase") == "demand"]
        row = dict(index)
        for metric, key in (("ttfb_ms", "first_body_ms_success"), ("total_ms", "total_ms_success"),
                            ("body_mbps", "body_bps_success"), ("per_object_total_mbps", "total_bps_success")):
            value = summary.get(key, {}).get("p50")
            row[metric] = value/1e6 if value is not None and metric.endswith("mbps") else value
        waits = [r["first_body_ms"] for r in demand if r.get("status") == 200 and r.get("first_body_ms") is not None]
        row["http_ttfb_stdev_ms"] = stdev(waits) if len(waits) >= 2 else None
        count = summary.get("cache_states", {})
        if demand and not all(r.get("status") == 200 for r in demand):
            row["demand_errors"] = sum(r.get("status") != 200 for r in demand)
        row.update({"aggregate_mbps": summary["aggregate_bps"]/1e6 if summary.get("aggregate_bps") is not None else None,
                    "attempts": summary.get("attempts"), "errors": summary.get("failed_attempts"),
                    "cancelled": summary.get("cancelled_attempts"), "rps": summary.get("requests_per_second"),
                    "hit_percent": summary.get("request_hit_percent"), "byte_hit_percent": summary.get("byte_hit_percent"),
                    "hits": count.get("HIT"), "misses": count.get("MISS"), "revalidated": count.get("REVALIDATED"),
                    "bypass": count.get("BYPASS"), "origin_bytes": at.get("origin", {}).get("demand", {}).get("bytes"),
                    "origin_requests": at.get("origin", {}).get("demand", {}).get("requests"),
                    "warm_origin_bytes": at.get("origin", {}).get("warm", {}).get("bytes"),
                    "warm_origin_requests": at.get("origin", {}).get("warm", {}).get("requests"),
                    "upstream_reconciled": at.get("upstream_responses_reconciled"),
                    "network_complete": network.get("complete"),
                    "demand_bytes": summary.get("successful_bytes")})
        cache = defaultdict(list)
        for request in demand:
            if request.get("status") == 200 and not request.get("error") and request.get("path", "").endswith(".ts"):
                label = request.get("cache_status") or "ORIGIN"
                cache[label].append(request["total_ms"])
        per_state.extend({"run_id": run, "rep": row["rep"], "condition": row["condition"], "level": row["level"],
                          "experiment": row["experiment"], "valid": row["valid"], "state": label,
                          "n_objects": len(values), "median_ms": median(values)}
                         for label, values in cache.items())
        resources = (read(root/"resources.json") or {}).get("samples", [])
        for service in ("origin", "edge1", "edge2", "generator", "portal"):
            observations = [s for sample in resources for s in sample.get("services") or [] if s["service"] == service]
            for metric, key, div in (("cpu", "cpu_percent_of_quota", 1), ("rss_mib", "memory_bytes", 1024**2)):
                values = [s[key]/div for s in observations if s.get(key) is not None]
                row[f"{service}_{metric}_median"] = median(values) if values else None
        retrans = (read(part/"tcp.json") or {}).get("retransmissions", {})
        row["tcp_retransmissions"] = sum(retrans.values()) if retrans else None
        restored = [e for e in network.get("events", []) if e["event"] == "restored"]
        qdiscs = [q for e in restored for raw in e.get("counters", {}).values() for q in raw["qdiscs"] if q["kind"] == "netem"]
        row["qdisc_drops"] = sum(q["drops"] for q in qdiscs) if qdiscs else None
        for event in network.get("applied", []):
            zero = network["demand_epoch"]["monotonic_s"]
            traces.append({"run_id": run, "experiment": row["experiment"], "rep": row["rep"], "level": row["level"],
                           "offset_s": event["profile"]["offset_s"], "duration_s": event["profile"]["duration_s"],
                           "confirmed_s": event["confirmed"]["monotonic_s"]-zero,
                           "admin_s": event["administrative_s"], "dispatch_s": event["dispatch_lag_s"],
                           "rate_mbps": event["profile"]["rate_mbps"], "method": event.get("installation_method")})
        clients = defaultdict(list)
        for req in demand:
            if req.get("status") == 200 and req.get("path", "").endswith(".ts") and req.get("total_bps") is not None:
                clients[req["client_id"]].append(req)
        for client, objects in clients.items():
            actual = sum(r["total_ms"] for r in objects)
            mixes.append({"run_id": run, "experiment": row["experiment"], "level": row["level"], "rep": row["rep"],
                          "valid": row["valid"], "client": client, "successful_objects": len(objects),
                          "service_time_mbps": sum(r["bytes"] for r in objects)*.008/actual if actual else None})
        routing = (read(part/"routing.json") or {}).get("decisions", [])
        decisions.extend({"run_id": run, "rep": row["rep"], "policy": d["policy"], "degraded": row.get("degraded"),
                          "edge": d.get("edge_id") or d.get("selected_edge"), "valid": row["valid"]} for d in routing)
        browser = read(evidence/(run+".reconciled.json"), {})
        if browser:
            metrics = browser["metrics"]
            for metric in ("startup_ms", "first_frame_ms", "stall_count", "stall_seconds", "active_seconds",
                           "rebuffering_ratio_percent", "avg_played_bitrate_bps", "quality_switches"):
                row[metric] = metrics.get(metric)
            row.update(coverage=browser["coverage"], portal_confirmed=browser["portal_confirmed"],
                       eligible_browser=browser["eligible"], native_ended=browser["native_ended"])
            raw = next(iter(lines(evidence/(run+".chrome.jsonl"))), {})
            waits = playback_waits(raw.get("session", {}))
            row.update(corroborated_waits=sum(not w["right_censored"] for w in waits),
                       corroborated_wait_s=sum(w["duration_ms"] for w in waits if not w["right_censored"])/1000,
                       right_censored_wait_s=sum(w["duration_ms"] for w in waits if w["right_censored"])/1000)
            elapsed = (row.get("active_seconds") or 0) + row["corroborated_wait_s"]
            row["corroborated_ratio_percent"] = 100*row["corroborated_wait_s"]/elapsed if elapsed else None
            for point in raw.get("session", {}).get("series", []):
                event = {"run_id": run, "rep": row["rep"], "mode": row["level"], "valid": row["valid"],
                         **point, "offset_s": point["offset_ms"]/1000+browser["player_started_after_demand_s"]}
                qoe.append(event)
        rows.append(row)
    return rows, traces, mixes, qoe, decisions, per_state


def summarize(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[profile_key(row)].append(row)
    out = []
    paired = []
    for key, values in groups.items():
        valid = [v for v in values if v["valid"]]
        base = dict(zip(("experiment", "condition", "level", "clients"), key))
        for metric in ("ttfb_ms", "total_ms", "body_mbps", "aggregate_mbps", "requests", "hit_percent",
                       "byte_hit_percent", "http_ttfb_stdev_ms", "origin_requests", "origin_bytes", "tcp_retransmissions",
                       "qdisc_drops", "startup_ms", "first_frame_ms", "stall_seconds", "active_seconds",
                       "rebuffering_ratio_percent", "avg_played_bitrate_bps", "corroborated_wait_s"):
            samples = [r[metric] for r in valid if r.get(metric) is not None]
            if not samples:
                continue
            iqr = None
            if len(samples) >= 2:
                q1, _, q3 = quantiles(samples, n=4, method="inclusive")
                iqr = q3-q1
            out.append({**base, "metric": metric, "runs_valid": len(valid), "runs_invalid": len(values)-len(valid),
                        "n": len(samples), "mean": mean(samples), "median": median(samples),
                        "stdev": stdev(samples) if len(samples)>1 else None, "iqr": iqr})
    baseline = { (r["experiment"], r["rep"], r["condition"], r["level"], r["clients"]): r
                for r in rows if r["valid"] }
    for key, edge in baseline.items():
        name, rep, cond, level, clients = key
        if name == "E01" and cond != "A" and level in ("base", "rtt50"):
            origin = baseline.get((name, rep, "A", level, clients))
            if not origin or origin["demand_key"] != edge["demand_key"]:
                continue
            if origin["origin_requests"] and origin["origin_bytes"]:
                paired.append({"experiment": name, "rep": rep, "condition": cond, "level": level,
                               "origin_run": origin["run_id"], "edge_run": edge["run_id"],
                               "delta_total_ms": edge["total_ms"]-origin["total_ms"],
                               "offload_requests_pct": 100*(1-edge["origin_requests"]/origin["origin_requests"]),
                               "offload_bytes_pct": 100*(1-edge["origin_bytes"]/origin["origin_bytes"]),
                               "warm_origin_bytes": edge["warm_origin_bytes"]})
        elif name == "E05" and level == "auto":
            fixed = baseline.get((name, rep, cond, "fixed", clients))
            if fixed:
                paired.append({"experiment": name, "rep": rep, "condition": cond, "level": level,
                               "fixed_run": fixed["run_id"], "auto_run": edge["run_id"],
                               "delta_stall_s": edge["stall_seconds"]-fixed["stall_seconds"],
                               "delta_corroborated_wait_s": edge["corroborated_wait_s"]-fixed["corroborated_wait_s"],
                               "delta_startup_ms": edge["startup_ms"]-fixed["startup_ms"]})
    return out, paired


def plots(destination, rows, events, mix, qoe, decisions, per_state, pairs):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    def save(name, fig):
        for extension in ("svg", "pdf", "png"):
            fig.savefig(destination/f"{name}.{extension}", bbox_inches="tight", dpi=170)
        plt.close(fig)

    def dots(name, title, ylabel, groups):
        groups = {k: v for k,v in groups.items() if v}
        if not groups:
            return
        fig, ax = plt.subplots(figsize=(max(5.2, .86*len(groups)), 3.5), layout="constrained")
        for idx, (label, values) in enumerate(groups.items()):
            ax.scatter([idx]*len(values), values, color="#2563a4", alpha=.72)
            ax.hlines(median(values), idx-.22, idx+.22, color="#9e4f37", linewidth=2)
        ax.set_xticks(range(len(groups)), [f"{label}\nn={len(v)}" for label, v in groups.items()], rotation=18)
        ax.set(title=title, ylabel=ylabel)
        ax.grid(axis="y", alpha=.25)
        save(name, fig)

    for experiment, metric, title, unit in (
            ("E01", "total_ms", "Tempo total por rodada e condição", "Mediana da rodada (ms)"),
            ("E02", "http_ttfb_stdev_ms", "Dispersão do primeiro byte sob jitter", "Desvio-padrão por rodada (ms)"),
            ("E03", "aggregate_mbps", "Vazão agregada da demanda", "Mb/s"),
            ("E04", "total_ms", "Perda e tempo total HTTP", "Mediana da rodada (ms)"),
            ("E05", "corroborated_wait_s", "Esperas corroboradas no Chrome", "Duração acumulada (s)")):
        values = defaultdict(list)
        for row in rows:
            if row["valid"] and row["experiment"] == experiment and row.get(metric) is not None:
                values[f"{row['condition']} · {row['level']}"].append(row[metric])
        dots(experiment.lower()+"-"+metric, title, unit, dict(sorted(values.items())))
    per_round = defaultdict(list)
    for row in mix:
        if row["experiment"] == "E03" and row["valid"] and row["service_time_mbps"] is not None:
            per_round[(row["level"], row["run_id"])].append(row["service_time_mbps"])
    values = defaultdict(list)
    for (level, _), bandwidths in per_round.items():
        values[level].append(median(bandwidths))
    dots("e03-vazao-individual", "Vazão útil por tempo de serviço dos segmentos", "Mediana por rodada (Mb/s)", values)
    values = defaultdict(list)
    for row in per_state:
        if row["experiment"] == "E01" and row["valid"] and row["level"] == "rtt50":
            values[row["condition"]+" · "+row["state"]].append(row["median_ms"])
    dots("cache-estados", "Objetos HLS com atraso adicional", "Mediana de segmentos por rodada (ms)", values)
    values = defaultdict(list)
    for row in pairs:
        if "offload_bytes_pct" in row:
            values[row["condition"]+" · "+row["level"]].append(row["offload_bytes_pct"])
    dots("offload", "Redução de bytes no Origin durante a demanda", "Offload (%)", values)
    if any(r["experiment"] == "E05" and r["valid"] for r in rows):
        fig, axes = plt.subplots(4, 1, figsize=(7.4, 8.0), sharex=True, layout="constrained")
        groups = defaultdict(list)
        for row in rows:
            if row["experiment"] == "E05" and row["valid"]:
                groups[row["rep"]].append(row)
        representative = next((group for group in groups.values() if len(group) == 2), next(iter(groups.values())))
        selected = representative
        for row in selected:
            data = [q for q in qoe if q["run_id"]==row["run_id"]]
            x = [q["offset_s"] for q in data]
            label = "ABR" if row["level"]=="auto" else "Fixo 720p"
            for axis, field, mult, ylabel in ((axes[0],"buffer_s",1,"Buffer (s)"),
                                               (axes[1],"bitrate_bps",1e-6,"Bitrate (Mb/s)"),
                                               (axes[2],"goodput_bps",1e-6,"Goodput observado (Mb/s)")):
                axis.plot(x, [q[field]*mult if q[field] is not None else float("nan") for q in data],
                          label=label)
                axis.set_ylabel(ylabel)
            agenda = [e for e in events if e["run_id"]==row["run_id"] and e["rate_mbps"] is not None]
            if agenda and x:
                axes[3].step([e["confirmed_s"] for e in agenda]+[max(x)],
                             [e["rate_mbps"] for e in agenda]+[agenda[-1]["rate_mbps"]],
                             where="post", label=label)
        axes[3].set(xlabel="Tempo desde a liberação da demanda (s)", ylabel="Taxa confirmada (Mb/s)")
        from matplotlib.ticker import MaxNLocator
        axes[2].yaxis.set_major_locator(MaxNLocator(5))
        for axis in axes:
            if selected:
                axis.legend()
            axis.grid(alpha=.25)
        save("qoe-cronologia", fig)
    counts = Counter((d["policy"], d["edge"] == d["degraded"]) for d in decisions if d["valid"] and d["policy"] != "manual")
    if counts:
        policies = sorted({key[0] for key in counts})
        other = [counts[p, False] for p in policies]
        fig, ax = plt.subplots(figsize=(6.3,3.5), layout="constrained")
        ax.bar(policies, other, label="Outro Edge")
        ax.bar(policies, [counts[p, True] for p in policies], bottom=other, label="Edge degradado")
        ax.set(ylabel="Seleções iniciais observadas")
        ax.legend()
        save("controller-roteamento", fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("workspace", "evidence", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--plots", action="store_true")
    parser.add_argument("--continuation", nargs=2, type=Path, metavar=("WORKSPACE", "EVIDENCE"))
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    first = retrieve(args.workspace, args.evidence)
    second = retrieve(*args.continuation) if args.continuation else [[] for _ in first]
    rows, events, mix, qoe, decisions, per_state = [old + new for old, new in zip(first, second)]
    stats, pairs = summarize(rows)
    for name, data in (("runs",rows), ("protocol_summary",stats), ("pairs",pairs), ("network_epochs",events),
                       ("client_tput",mix), ("qoe_trace",qoe), ("decisions",decisions), ("cache_states",per_state)):
        table(args.output/(name+".csv"),data)
    (args.output/"statistics.json").write_text(json.dumps({"runs":rows, "summary":stats, "pairs":pairs},
                                   indent=2,ensure_ascii=False)+"\n", encoding="utf-8")
    if args.plots:
        plots(args.output,rows,events,mix,qoe,decisions,per_state,pairs)


if __name__=="__main__":
    main()
