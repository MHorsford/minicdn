
"""Confere integridade e gates nos artefatos do laboratório."""
from collections import Counter
from pathlib import Path
import hashlib
import json
import sys

base=Path(sys.argv[1])
fixture=Path(sys.argv[2])
runs={}
for name in ("load-one","load-five","load-ten","load-replay","load-explore"):
    folder=base/name
    def read(key):
        return json.loads((folder/(key+".json")).read_text())
    m,s,rows,c,e=(read(key) for key in ("manifest","summary","requests","clients","events"))
    assert m["active_at_close"]==0
    assert s["attempts"]>0
    assert m["bytes_admitted"]==sum(r["bytes"] for r in rows)
    for row in rows:
        path=row["path"]
        if row["phase"]=="demand" and not row["error"]:
            with (fixture/"public"/path.lstrip("/")).open("rb") as file:
                assert hashlib.file_digest(file,"sha256").hexdigest()==row["sha256"],path
            assert row["request_id"],row
            if row["destination"]!="origin":
                assert row["observed_edge"]==row["destination"]
                assert row["cache_status"] in ("MISS","HIT")
    runs[name]=(m,s,c,e,read("trace"),rows)
    print(name, "clientes",len(c),"GETs",s["attempts"],"destinos",s["attempts_by_destination"],
          "cache",s["cache_states"],"pico pendentes",m["peak_inflight_gets"],
          "RSS KiB",m["generator_peak_rss_kib"])
for name,n in (("load-one",1),("load-five",5),("load-ten",10)):
    assert len(runs[name][2])==n
    assert not any(c["state"]!="completed" for c in runs[name][2])
    assert runs[name][1]["unrequested_planned"]==0
a,b=runs["load-ten"],runs["load-replay"]
assert a[4]==b[4] and a[0]["trace_sha256"]==b[0]["trace_sha256"]
assert {p["asset"]["profile"] for p in a[4]}=={"fixed","480p"}
assert a[1]["attempts_by_destination"]["edge-01"] > a[1]["attempts_by_destination"]["edge-02"]
assert b[1]["attempts_by_destination"]["edge-02"] > b[1]["attempts_by_destination"]["edge-01"]
assert any(r.get("extinf_s") and r["planned_ms"] is not None and r["lateness_ms"] is not None for r in a[5])
timing=[p["arrival_s"] for p in a[4] if p["group_id"]=="dirigido"]
assert timing==[0,.3,.6]
m,s,c,e,_,_=runs["load-explore"]
assert m["state"]["status"]=="cancelled"
assert any(item["action"]=="add_group" and item["group_id"]=="segundo" for item in e)
assert any(item["action"]=="resize" and item["clients"]==["principal-0003","principal-0004"] for item in e)
assert Counter(i["state"] for i in c)["cancelled"]>=2
print("C01–C03/L01–L03: SHA-256, replay invariável, 1/5/10, dois Edges, demanda desigual, entradas graduais, cancelamento e redução determinística.")
