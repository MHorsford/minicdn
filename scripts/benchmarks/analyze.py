"""Análise reproduzível da 04.7. Experimentos, requisições e sessões em tabelas próprias."""
from collections import Counter, defaultdict
import csv
import gzip
import json
import math
from pathlib import Path
from random import Random
from statistics import mean, median, stdev
from tempfile import TemporaryDirectory
import sys

from loadgen.report import summarize
from experiment_records import attribution


def load(path):
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8") as file:
        return json.load(file)


def ndjson(path):
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def write_csv(path, rows):
    fields = list(dict.fromkeys(key for row in rows for key in row))
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f,fieldnames=fields,lineterminator="\n")
        if rows:
            writer.writeheader()
            writer.writerows({key: json.dumps(value,ensure_ascii=False) if isinstance(value,(dict,list)) else value
                              for key,value in row.items()} for row in rows)


def percentile(xs, q, minimum):
    return sorted(xs)[max(0, math.ceil(q*len(xs))-1)] if len(xs)>=minimum else None


def stats(xs):
    clean = sorted(value for value in xs if value is not None)
    if not clean:
        return {"n":0,"mean":None,"median":None,"sd":None,"iqr":None,"p95":None,"p99":None}
    return {"n":len(clean), "mean":mean(clean), "median":median(clean),
            "sd":stdev(clean) if len(clean)>1 else None,
            "iqr":percentile(clean,.75,4)-percentile(clean,.25,4) if len(clean)>=4 else None,
            "p95":percentile(clean,.95,20), "p99":percentile(clean,.99,100)}


def paired_bootstrap(xs, seed):
    if len(xs)<5:
        return (None,None)
    rng = Random(seed)
    samples = [mean(rng.choices(xs,k=len(xs))) for _ in range(3000)]
    return percentile(samples,.025,1),percentile(samples,.975,1)


def cache_prices(at, reference):
    a, b = reference["origin"]["demand"], at["origin"]["demand"]
    w = at["origin"]["warm"]
    return {f"offload_{kind}_pct": 100*(1-b[kind]/a[kind]) if a[kind] else None for kind in ("requests","bytes")} | {
            f"offload_with_warm_{kind}_pct": 100*(1-(b[kind]+w[kind])/a[kind]) if a[kind] else None
            for kind in ("requests","bytes")}


def resources(result, part, item, service_rows):
    at = part.get("attribution",{})
    samples = result.get("resources",{}).get("samples",[])
    t0, t1 = at.get("demand_start_utc"), at.get("demand_end_utc")
    for sample in samples:
        for service in sample.get("services") or []:
            service_rows.append({**item,"utc":sample["utc"],"in_demand":bool(t0 and t1 and t0<=sample["utc"]<=t1),
                                 **service})
    engine = part.get("resources", [])
    value = lambda rows, key: max((row[key] for row in rows if row.get(key) is not None),default=None)
    return {"resource_n":sum(bool(row.get("services")) for row in samples),
            "generator_loop_lag_ms":value(engine,"loop_lag_ms"),
            "generator_rss_bytes":value(engine,"rss_bytes"),
            "generator_cpu_delta_s": (
                engine[-1]["cpu_s"]-engine[0]["cpu_s"] if len(engine)>1
                and engine[0].get("cpu_s") is not None and engine[-1].get("cpu_s") is not None else None)}


def reconcile(part, scenario, stored):
    # Remonta os caminhos que attribution() consome a partir dos brutos sanitizados.
    with TemporaryDirectory(prefix="minicdn-benchmark-analysis.") as temp:
        root=Path(temp)
        (root/"planning").mkdir()
        for name in ("edges","origin","requests","planning/requests"):
            if name in part:
                (root/(name+".jsonl")).write_text("".join(json.dumps(row)+"\n" for row in part[name]))
        for name in ("trace","events","warm","summary"):
            if name in part:
                (root/(name+".json")).write_text(json.dumps(part[name]))
        computed=attribution(root,scenario,part.get("corpus",{}))
        assert all(computed[key]==value for key,value in stored.items()), stored


def read_all(evidence):
    index = ndjson(evidence/"main.jsonl")
    replays = ndjson(evidence/"preparation-retry.jsonl")
    index.extend(replays)
    planned = load(evidence/"protocol.json")
    absent = [row for row in planned["matrix"] if row["sequence"] not in {item["sequence"] for item in index}]
    runs, requests, decisions, browser, timeline, samples = [], [], [], [], [], []
    origins, references = {}, {}
    for item in index:
        run_id=item.get("run_id")
        if not run_id:
            runs.append(item)
            continue
        result=load(evidence/"raw"/(run_id+".json.gz"))
        part=result.get("round",{})
        at=part.get("attribution",{})
        summary=part.get("summary",{})
        all_rows=part.get("requests",[])
        if at and "scenario" in result:
            reconcile(part,result["scenario"],at)
        if summary:
            assert summarize(all_rows,summary["window_ms"],summary["planned_unique"])==summary, run_id
        label={key:item.get(key) for key in ("run_id","condition","clients","rep","block","policy","state")}
        req=[row for row in all_rows if row["phase"]=="demand"]
        ok=[row for row in req if row["status"]==200 and not row["error"]]
        group=part.get("routing",{}).get("decisions",[])
        automatic=[row for row in group if row["policy"]!="manual"]
        segments=[row for row in ok if row["kind"]=="segment"]
        by_edge=Counter(row.get("edge_id") for row in automatic)
        decisions.extend({**decision,"engine_run_id":decision.get("run_id"),**label,
                          "applied_policy":decision["policy"]} for decision in group)
        requests.extend({**row,"engine_run_id":row.get("run_id"),**label} for row in all_rows)
        origins[run_id]=at
        if item["state"]=="completed" and item["condition"]=="A":
            references[item["block"]]=at
        auto_ok=[row for row in ok if row.get("group_id")=="automatico"]
        auto_ms=[row["total_ms"] for row in auto_ok]
        prepared=result.get("cache_storage",{})
        policy_comparable = (item["condition"]=="R" and len(group)==10 and bool(part.get("manifest",{}).get("trace_sha256"))
                             and summary.get("planned_unique")==30 and summary.get("requested_unique")==30)
        flat={**item,"routing_plan_complete":policy_comparable,"planned":summary.get("planned_unique"),"successful":summary.get("successful_attempts"),
              "errors":summary.get("failed_attempts"),"retries":summary.get("retries"),"cancelled":summary.get("cancelled_attempts"),
              "timeouts":sum(row.get("timeout") is True for row in req),
              "total_ms_median":median([row["total_ms"] for row in ok]) if ok else None,
              "total_ms_p95":percentile([row["total_ms"] for row in ok],.95,20),
              "first_body_ms_median":stats([row["first_body_ms"] for row in ok])["median"],
              "segment_total_ms_median":stats([row["total_ms"] for row in segments])["median"],
              "segment_goodput_bps_median":stats([row["body_bps"] for row in segments])["median"],
              "body_bps_median":stats([row["body_bps"] for row in ok])["median"],
              "total_bps_median":stats([row["total_bps"] for row in ok])["median"],
              "aggregate_bps":summary.get("aggregate_bps"),"requests_per_second":summary.get("requests_per_second"),
              "window_ms":summary.get("window_ms"),"hit_pct":summary.get("request_hit_percent"),
              "byte_hit_pct":summary.get("byte_hit_percent"),"cache_bytes":summary.get("eligible_cache_bytes"),
              "delivered_bytes":summary.get("successful_bytes"),
              "automatic_edge_01":by_edge["edge-01"] if automatic else None,
              "automatic_edge_02":by_edge["edge-02"] if automatic else None,
              "automatic_total_ms_median":median(auto_ms) if auto_ms else None,
              "automatic_goodput_bps_median":stats([row["body_bps"] for row in auto_ok])["median"],
              "automatic_requests":len([row for row in req if row.get("group_id")=="automatico"]) if item["condition"]=="R" else None,
              "directed_requests":len([row for row in req if row.get("group_id")=="dirigido"]) if item["condition"]=="R" else None,
              "cache_edge_01_artifact_bytes":prepared.get("edge-01",{}).get("bytes"),
              "cache_edge_02_artifact_bytes":prepared.get("edge-02",{}).get("bytes"),
              "probe_edge_01_ms":next((row["probe"].get("http_elapsed_ms") for row in result.get("events",[])
                                       if row.get("event")=="preflight_probe" and row["probe"]["port"]==47181),None),
              "probe_edge_02_ms":next((row["probe"].get("http_elapsed_ms") for row in result.get("events",[])
                                       if row.get("event")=="preflight_probe" and row["probe"]["port"]==47182),None),
              **resources(result, part,label,samples)}
        for phase in ("demand","warm","preflight","unmatched"):
            for metric,value in at.get("origin",{}).get(phase,{}).items():
                flat[f"origin_{phase}_{metric}"]=value
        runs.append(flat)
    for row in runs:
        reference=references.get(row["block"])
        current=origins.get(row.get("run_id"))
        if reference and current and row["state"]=="completed" and current["comparison_key"]==reference["comparison_key"]:
            row.update(cache_prices(current, reference))
    for path in sorted((evidence/"qoe").glob("*.json.gz")):
        sample=load(path)
        if "plan" not in sample:
            continue
        conditions={**sample["plan"],"exit":sample.get("exit",{}).get("status")}
        if "browser" not in sample:
            browser.append(conditions)
            continue
        data=sample["browser"]["session"]
        network=sample["browser"]["network"]
        alias={r["request_id"] for kind in ("origin","edges") for r in sample.get(kind,[])}
        correlated={row["headers"].get("x-request-id") for row in network}
        browser.append({**conditions,"session_id":data["session_id"],"status":data["status"],
                        **{k:v for k,v in data["summary"].items() if k!="cache_statistics"},
                        "confirmed":data["summary"]["cache_statistics"]["stages"]["network"]["requests"],
                        "unconfirmed":data["summary"]["cache_statistics"]["stages"]["unconfirmed"]["requests"],
                        "browser_cache":data["summary"]["cache_statistics"]["stages"]["browser-cache"]["requests"],
                        "observed":len(network),"matched_server_ids":len(correlated & alias)})
        for point in data["series"]:
            timeline.append({"condition":conditions["condition"],"session_id":data["session_id"],"kind":"sample",**point})
        for row in data["requests"]:
            if row["kind"]=="segment" and row["throughput_bps"] is not None:
                timeline.append({"condition":conditions["condition"],"session_id":data["session_id"],"kind":"object",
                                 "offset_ms":row["offset_ms"],"throughput_bps":row["throughput_bps"]})
    return planned, absent, runs, requests, decisions, browser, timeline, samples


def analyze(evidence, output):
    output.mkdir(exist_ok=True)
    protocol, absent, runs, requests, decisions, browser, timeline, resources = read_all(evidence)
    metrics=("total_ms_median","first_body_ms_median","body_bps_median","total_bps_median",
             "segment_total_ms_median","segment_goodput_bps_median",
             "aggregate_bps","requests_per_second","hit_pct","byte_hit_pct","origin_demand_requests",
             "origin_demand_bytes","origin_warm_requests","origin_warm_bytes","generator_loop_lag_ms",
             "probe_edge_01_ms","probe_edge_02_ms","automatic_total_ms_median","automatic_goodput_bps_median","offload_requests_pct","offload_bytes_pct","offload_with_warm_bytes_pct")
    collect = defaultdict(list)
    summary = {"planned_http_runs":len(protocol["matrix"]), "observed_http_attempts":len(runs),
               "observed_http_sequences":len({row["sequence"] for row in runs}),
               "missing_http_sequences":[row["sequence"] for row in absent],
               "http_status":Counter(row["state"] for row in runs), "planned_browser":len(protocol["browser"]),
               "observed_browser":len(browser),"browser_exit":Counter(str(row.get("exit")) for row in browser)}
    for row in runs:
        collect[row["condition"],row["clients"],row.get("policy") or ""].append(row)
    grouped=[]
    for (cond,n,policy), rows in sorted(collect.items()):
        valid=[row for row in rows if row["state"]=="completed"]
        routing_observations=[row for row in rows if row.get("routing_plan_complete")]
        analysis_rows = routing_observations if cond=="R" else valid
        successful_ids={row["run_id"] for row in analysis_rows}
        completed=[row for row in requests if row["run_id"] in successful_ids and row["phase"]=="demand"
                   and row["status"]==200 and not row["error"]]
        group={"condition":cond,"clients":n,"policy":policy,"runs":len(rows),"completed_runs":len(valid),
               "analysis_runs":len(analysis_rows),"failures":sum((row.get("errors") or 0) for row in rows),
               "cancelled":sum((row.get("cancelled") or 0) for row in rows)}
        group.update({metric+"_"+k:v for metric in metrics for k,v in stats([row.get(metric) for row in analysis_rows]).items()})
        for name in ("total_ms","first_body_ms","body_bps","total_bps"):
            group.update({name+"_pooled_"+k:v for k,v in stats([row.get(name) for row in completed]).items()})
        grouped.append(group)
    paired=[]
    completed={(r["block"],r["condition"]):r for r in runs if r["state"]=="completed" and r["condition"]!="R"}
    for n in (1,5,10):
        for left,right in (("A","B"),("B","C"),("C","D"),("A","D")):
            pairs=[(row,completed[block,right]) for (block,cond),row in completed.items()
                   if cond==left and row["clients"]==n and (block,right) in completed]
            for metric in ("total_ms_median","first_body_ms_median","aggregate_bps","origin_demand_bytes"):
                values=[(a[metric],b[metric]) for a,b in pairs if a.get(metric) is not None and b.get(metric) is not None]
                raw=[b-a for a,b in values]
                pct=[100*(b-a)/a for a,b in values if a!=0]
                lo,hi=paired_bootstrap(raw,protocol["seed"])
                paired.append({"clients":n,"left":left,"right":right,"metric":metric,
                               **stats(raw),"median_relative_pct":stats(pct)["median"],"bootstrap95_low":lo,"bootstrap95_high":hi})
    for name,data in (("runs",runs),("grouped",grouped),("requests",requests),("decision",decisions),
                      ("browser",browser),("browser-timeline",timeline),("containers",resources),("paired",paired)):
        write_csv(output/(name+".csv"),data)
    (output/"summary.json").write_text(json.dumps(summary,indent=2)+"\n")
    print(json.dumps(summary,indent=2))


if __name__=="__main__":
    analyze(*(Path(arg) for arg in sys.argv[1:]))
