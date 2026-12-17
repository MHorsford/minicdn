"""Conferência de cobertura e equivalência da 04.7, incluindo parciais."""
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import sys

from analyze import load, ndjson


def check(root):
    protocol=load(root/"protocol.json")
    assert (root/"protocol.sha256").read_text().split()[0]==sha256((root/"protocol.json").read_bytes()).hexdigest()
    rows=ndjson(root/"main.jsonl")+ndjson(root/"preparation-retry.jsonl")
    attempted=Counter(row["state"] for row in rows)
    valid=[row for row in rows if row["state"]=="completed"]
    assert len(valid)==len({row["sequence"] for row in valid}), "Sequência válida duplicada."
    blocks=defaultdict(list)
    for row in valid:
        data=load(root/"raw"/(row["run_id"]+".json.gz"))["round"]
        at=data["attribution"]
        blocks[row["block"]].append((row,at))
        assert at["cache_observed_expected"] in (True,None) and at["comparison_key"]
        assert data["summary"]["planned_unique"]==data["summary"]["requested_unique"]
        ctrl=data.get("routing",{}).get("decisions",[])
        if row["condition"]=="R":
            assert Counter(value["policy"] for value in ctrl)=={"manual":6,row["policy"]:4}
            assert all(value["edge_id"]=="edge-01" for value in ctrl if value["policy"]=="manual")
            assert all(value["previous_edge"] is None for value in ctrl)
    for values in blocks.values():
        assert len({at["comparison_key"] for _,at in values})==1, "Trace distinto dentro de um bloco."
        assert len({at["placement_key"] for row,at in values if row["condition"] in "BCD"})<=1
    cache=[row for row in valid if row["condition"] in "ABCD"]
    trial_records=[row for row in rows if row["condition"]=="R" and row.get("run_id")]
    traces=defaultdict(set)
    route=[]
    for row in trial_records:
        data=load(root/"raw"/(row["run_id"]+".json.gz"))["round"]
        manifest=data.get("manifest",{})
        summary=data.get("summary",{})
        if (not manifest.get("trace_sha256") or summary.get("planned_unique")!=30
               or summary.get("requested_unique")!=30):
            continue
        counts=Counter(value["policy"] for value in data.get("routing",{}).get("decisions",[]))
        if counts!={"manual":6,row["policy"]:4}:
            continue
        traces[row["block"]].add(manifest["trace_sha256"])
        route.append(row)
    assert all(len(keys)==1 for keys in traces.values()), "R recompilou demanda diferente."
    routing_failures=[row["run_id"] for row in route if row["state"]!="completed"]
    browser=Counter()
    failures=[]
    for item in sorted((root/"qoe").glob("*.json.gz")):
        data=load(item)
        plan=data["plan"]
        if data.get("exit",{}).get("status")==0:
            session=data["browser"]["session"]
            assert session["status"]=="ended" and session["browser_cache_mode"]=="experimental"
            browser[plan["condition"]]+=1
        else:
            failures.append(item.name)
    expected=Counter(row["condition"] for row in protocol["browser"])
    return {"http_attempts":attempted,"cache_by_count":{str(n):Counter(
                row["condition"] for row in cache if row["clients"]==n) for n in (1,5,10)},
            "route_by_policy":Counter(row["policy"] for row in route),
            "routing_delivery_failures":routing_failures,"browser":browser,
            "browser_failures":failures,"cache_complete":sum(row["condition"] in "ABCD"
                for row in protocol["matrix"])==len(cache),"routing_complete":sum(row["condition"]=="R"
                for row in protocol["matrix"])==len(route),"browser_complete":browser==expected}


if __name__=="__main__":
    print(json.dumps(check(Path(sys.argv[1])),indent=2))
