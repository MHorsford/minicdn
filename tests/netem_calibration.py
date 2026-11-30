"""Calibração dirigida e regressão local da Fase 05.1."""
from contextlib import contextmanager
import argparse
import hashlib
import json
from pathlib import Path
import re
import secrets
import select
import signal
from statistics import median, stdev
import subprocess
import sys
import time
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from netem.lab import ENV, Lab, cancel, docker, lock, write
from netem.profile import IPS, Profile

BASE = Profile(json.loads(Path("scenarios/network/baseline.json").read_text())).values
LIMITS = {"rtt_delta_tolerance_ms": 8, "control_delta_tolerance_ms": 6,
          "rate_mbps": [4.0, 5.3], "jitter_std_ms": [5, 15],
          "loss_pct": [.35, 1.65], "loss_n": 2500}
ROUTES = [("generator", "edge1"), ("generator", "edge2"), ("generator", "origin"),
          ("edge1", "origin"), ("edge2", "origin"), ("generator", "portal")]
ADMIN_IMAGE = "minicdn-media-manager:latest"
PLAYER = "http://127.0.0.1:8090"
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *_args, **_kwargs):
        return None


OPENER = build_opener(ProxyHandler({}), NoRedirect())
CORS = {"Origin": PLAYER}
EXPERIMENTAL = {**CORS, "Accept": "application/vnd.minicdn.browser-experimental",
                "Cache-Control": "no-cache", "Pragma": "no-cache"}


def request(port, uri, headers=None, decode=False):
    before = time.monotonic()
    query = Request(f"http://127.0.0.1:{port}{uri}", headers=headers or {})
    with OPENER.open(query, timeout=4) as r:
        raw = r.read(2_000_001)
        if len(raw) > 2_000_000:
            raise RuntimeError("Excedeu teto de corpo HLS da fixture.")
        return {"elapsed_ms": (time.monotonic()-before)*1000, "status": r.status,
                "headers": {k.lower(): v for k, v in r.headers.items()}, "bytes": len(raw),
                "sha256": hashlib.sha256(raw).hexdigest(),
                **({"body":json.loads(raw)} if decode else {})}


def retry(action, seconds=22):
    until = time.monotonic()+seconds
    while True:
        try:
            return action()
        except (OSError, RuntimeError):
            if time.monotonic() >= until:
                raise
            time.sleep(.3)


@contextmanager
def applied(lab, name, **fields):
    profile = Profile({**BASE, **fields})
    owner = "calibrate-" + name
    with lock(lab.work/"lock"):
        lab.apply(profile, owner)
    try:
        yield
    finally:
        with lock(lab.work/"lock", blocking=True):
            lab.reset(owner)


def diagnostics():
    return {role: request(port, "/_diag/media", CORS)
            for role, port in (("edge1",47181), ("edge2",47182))}


def administration(target):
    return {"portal": request(8090,"/api/edges", {"X-MiniCDN-Control":"1"}),
            "catalog": request(47089,"/api/v1/catalog", CORS),
            "manager_loopback": json.loads(docker("exec", target, "python", "-c",
                "import os,json; from base64 import b64encode; from urllib.request import Request,urlopen;"
                "headers={'Authorization':'Basic '+b64encode(('admin:'+os.environ['ADMIN_PASSWORD']).encode()).decode()};"
                "r=urlopen(Request('http://127.0.0.1:8000/api/media',headers=headers),timeout=3);"
                "print(json.dumps({'status':r.status,'bytes':len(r.read())}))"))}


def pings(lab):
    rows = {}
    for source, dest in ROUTES:
        output = lab.helper_exec(lab.owners()["helpers"][source], "ping", "-n",
                                 "-c", "9", "-i", ".10", "-W", "1",
                                 IPS.get(dest,"10.229.44.7"))
        times = [float(x) for x in re.findall(r"time=([\d.]+) ms", output)]
        if len(times) != 9:
            raise RuntimeError(f"Sonda incompleta: {source} {dest}")
        rows[f"{source}-{dest}"] = {"rtt_ms": times, "median_ms": median(times), "stdout": output}
    return rows


def clocks(helpers, roles):
    code = """
import json,os
from pathlib import Path
print(json.dumps({"boot":Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
    "namespace":os.readlink("/proc/self/ns/time"),
    "monotonic_offset":next(x.split()[1:] for x in Path("/proc/self/timens_offsets").read_text().splitlines()
                             if x.split()[0]=="monotonic")}))
"""
    return {role: json.loads(docker("exec",helpers[role],"python","-c",code))
            for role in roles}


def flow(lab, kind, count=250, *, source="generator", target="edge1"):
    helpers = lab.owners()["helpers"]
    roles = (source, target)
    start_clocks = clocks(helpers, roles) if kind=="udp" else None
    script = ("python", "-u", "/measure.py")
    receiver = subprocess.Popen(["docker", "exec", helpers[target], *script,
                                 "recv", kind, IPS[target]],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=ENV)
    try:
        if not select.select([receiver.stdout], [], [], 6)[0]:
            raise RuntimeError("Receptor local sem prontidão.")
        if not json.loads(receiver.stdout.readline()).get("ready"):
            raise RuntimeError("Receptor local não ficou pronto.")
        sent = json.loads(docker("exec", helpers[source], *script, "send", kind, IPS[target],
                                 "--count", str(count), seconds=24))
        out, err = receiver.communicate(timeout=20)
        if receiver.returncode:
            raise RuntimeError(err)
        data = json.loads(out)
        return {"sender": sent, "receiver": data, "clocks_before": start_clocks,
                "clocks_after": clocks(helpers, roles) if kind=="udp" else None}
    finally:
        if receiver.poll() is None:
            # O receptor tem prazo próprio. A parada do projeto também encerra execs pendentes.
            receiver.terminate()
            receiver.wait(timeout=4)


def cpu_sample(data):
    return {
        "kind": "instantaneous",
        "rows": docker("stats", "--no-stream", "--format",
                       "{{.Name}}|{{.CPUPerc}}|{{.MemUsage}}", *data["ids"].values(), seconds=22).splitlines()
    }


def established(lab):
    output = docker("exec", lab.owners()["helpers"]["edge1"], "cat", "/proc/net/tcp")
    return [hashlib.sha256((" ".join(columns[1:3])+" "+columns[9]).encode()).hexdigest()[:16]
            for line in output.splitlines()[1:] if (columns := line.split())[2] == "022CE50A:0050"
            and columns[3]=="01"]


def elapsed_body(flow_record):
    data = flow_record["receiver"]
    return data["received_bytes"] * 8000 / data["body_ns"]


def udp_metrics(flow_record):
    sent = flow_record["sender"]
    samples = flow_record["receiver"]["received"]
    before, after = flow_record["clocks_before"], flow_record["clocks_after"]
    if before != after or len({(clock["boot"], tuple(clock["monotonic_offset"]))
                               for clock in before.values()}) != 1:
        raise RuntimeError("CLOCK_MONOTONIC não sincronizado entre as sondas.")
    ids = sorted({seq for seq, *_ in samples})
    if any(not 0 <= seq < sent["sent"] or sent["sent_ns"][seq] != start or end < start
           for seq,start,end in samples):
        raise RuntimeError("Sonda UDP fora da execução.")
    deltas = [(end-start)/1e6 for seq,start,end in sorted(samples)]
    return {"sent": sent["sent"], "received": len(ids),
            "loss_pct": 100 * (sent["sent"]-len(ids))/sent["sent"],
            "one_way_median_ms": median(deltas), "one_way_std_ms": stdev(deltas),
            "out_of_order_pairs": sum(a[0]>b[0] for a,b in zip(samples,samples[1:]))}


def hls(lab, fixture):
    manifest = json.loads((fixture/"catalog.json").read_text())[0]["manifest_path"]
    segment = manifest.rsplit("/",1)[0]+"/segment00000.ts"
    segment2 = segment.replace("00000.ts","00001.ts")
    results = {}
    for role,port in (("origin",47080),("edge2",47182),("edge1",47181)):
        results[role] = {"manifest": request(port,manifest, CORS if role=="origin" else EXPERIMENTAL),
                         "segment": request(port,segment,CORS if role=="origin" else EXPERIMENTAL)}
    for item,uri in (("manifest",manifest),("segment",segment)):
        digest = hashlib.sha256((fixture/"public"/uri.lstrip("/")).read_bytes()).hexdigest()
        assert all(row[item]["sha256"]==digest for row in results.values())
    for role in ("edge1","edge2"):
        for row in results[role].values():
            assert row["headers"]["x-cache-status"]=="MISS"
            assert row["headers"]["access-control-allow-origin"]==PLAYER
            assert row["headers"]["x-minicdn-browser-cache"]=="experimental-v1"
            assert row["headers"]["cache-control"]=="no-store"
        hit = request(47181 if role=="edge1" else 47182,segment,EXPERIMENTAL)
        assert hit["headers"]["x-cache-status"]=="HIT"
        assert hit["sha256"]==results[role]["segment"]["sha256"]
        results[role]["hit"] = hit
    return results, segment2


def generator(lab, fixture):
    media = json.loads((fixture/"catalog.json").read_text())[0]
    _, _, media_id, version, _ = media["manifest_path"].split("/")
    scenario = {"schema_version":1, "name":"netem-cancel", "seed":51, "mode":"frozen",
        "global_limits":{"clients":1,"connections":1,"rps":4,"mib":4,"duration_s":12},
        "groups":[{"id":"single","clients":1,"destination":"automatic","policy":"round-robin",
                   "workload":"paced","duration_s":10,"max_requests":10,"prefetch_s":0,
                   "assets":[{"media_id":media_id,"version":version,"profile":"fixed"}]}]}
    code = """
import json,time,sys
from urllib.request import Request,urlopen
base='http://127.0.0.1:8110'
def call(path,method='GET',data=None):
    request=Request(base+path,method=method,data=data,headers={'Content-Type':'application/json'})
    with urlopen(request,timeout=4) as response:
        return json.load(response)
created=call('/runs','POST',sys.argv[1].encode())
path='/runs/netem-cancel'
for _ in range(35):
    running=call(path)
    if (running.get('status')=='running' and
        running.get('groups',{}).get('single',{}).get('attempts',0)>0):
        break
    time.sleep(.2)
cancelled=call(path,'DELETE')
print(json.dumps({'created':created,'before':running,'after':cancelled}))
"""
    result = json.loads(docker("exec", lab.owners()["ids"]["generator"], "python", "-c", code,
                               json.dumps({"run_id":"netem-cancel","scenario":scenario}), seconds=20))
    group = result["after"]["groups"]["single"]
    assert result["before"]["status"]=="running" and result["after"]["status"]=="cancelled"
    assert result["after"]["finalized"] and group["active"]==0 and group["attempts"]>0
    return result


def main(lab, fixture, evidence):
    evidence.mkdir()
    write(evidence/"tolerances.json",LIMITS)
    result = {}
    admin = lab.project+"-manager-test"
    docker("image","inspect",ADMIN_IMAGE)
    try:
        docker("run","-d","--name",admin,"--label","org.minicdn.netem.test="+lab.project,
               "--network","none","--pull","never","--cap-drop","ALL",
               "--memory","128m","--cpus",".35","--pids-limit","32","--tmpfs","/media:uid=10001,gid=10001,size=16m",
               "--tmpfs","/state:uid=10001,gid=10001,size=16m","-e","MIN_FREE_MIB=1",
               "-e","ADMIN_PASSWORD="+secrets.token_urlsafe(20),ADMIN_IMAGE)
        retry(lambda: administration(admin))
        result["baseline"] = pings(lab)
        result["baseline_admin"] = administration(admin)
        result["baseline_probes"] = diagnostics()
        write(evidence/"baseline.json",result)
        with applied(lab,"client-edge-01",delay_ms=25):
            result["client-edge-01"] = pings(lab)
            result["client-edge-01_admin"] = administration(admin)
            result["client-edge-01_probes"] = diagnostics()
            result["client-edge-01_stats"] = lab.verify()
        write(evidence/"isolation-client.json",result)
        result["hls"], cold = hls(lab,fixture)
        write(evidence/"hls-baseline.json",result["hls"])
        with applied(lab,"edge-01-origin",link="edge-01-origin",delay_ms=25):
            result["edge-01-origin"] = pings(lab)
            result["edge-01-origin_admin"] = administration(admin)
            result["edge-01-origin_probes"] = diagnostics()
            miss = request(47181,cold,EXPERIMENTAL)
            sockets = established(lab)
            # Um objeto diferente mantém a consulta ao Origin e permite verificar o pool.
            next_cold = cold.replace("00001.ts","00002.ts")
            alternate = request(47181,next_cold,EXPERIMENTAL)
            same_socket = sorted(set(sockets)&set(established(lab)))
            hit = request(47181,cold,EXPERIMENTAL)
            assert miss["sha256"]==hit["sha256"]==hashlib.sha256((fixture/"public"/cold.lstrip("/")).read_bytes()).hexdigest()
            assert [r["headers"]["x-cache-status"] for r in (miss,alternate,hit)]==["MISS","MISS","HIT"]
            result["hls_degraded"] = {"miss":miss,"next_miss":alternate,"hit":hit,
                                      "established_socket_in_both_misses":same_socket}
            result["generator"] = generator(lab,fixture)
            result["edge-01-origin_stats"] = lab.verify()
        write(evidence/"isolation-upstream.json",result)
        result["restored"] = pings(lab)
        result["restored_admin"] = administration(admin)
        write(evidence/"isolation.json",result)
        # As medições de transporte ocorrem com um receptor e um emissor.
        result["tcp_baseline"] = flow(lab,"tcp")
        udp_transport(lab, result, evidence)
        summary(result,evidence)
        write(evidence/"resources.json",cpu_sample(lab.owners()))
    finally:
        docker("stop","-t","2",admin,seconds=14)
        write(evidence/"restored-qdiscs.json",lab.verify())


def udp_transport(lab, result, evidence):
    result["udp_baseline"] = flow(lab,"udp",2500)
    write(evidence/"transport-baseline.json",{"tcp":result["tcp_baseline"],"udp":result["udp_baseline"]})
    if "rate" not in result:
        with applied(lab,"rate",direction="forward",rate_mbps=5):
            result["rate"] = flow(lab,"tcp")
            result["rate_stats"] = lab.verify()
        write(evidence/"rate.json",{"flow":result["rate"],"qdiscs":result["rate_stats"]})
    with applied(lab,"jitter",direction="forward",delay_ms=40,jitter_ms=10,distribution="normal"):
        result["jitter"] = flow(lab,"udp")
        result["jitter_stats"] = lab.verify()
    write(evidence/"jitter.json",{"flow":result["jitter"],"qdiscs":result["jitter_stats"]})
    with applied(lab,"loss",direction="forward",loss_pct=1):
        result["loss"] = flow(lab,"udp",2500)
        result["loss_stats"] = lab.verify()
    write(evidence/"loss.json",{"flow":result["loss"],"qdiscs":result["loss_stats"]})


def repeat_udp(lab, fixture, evidence, prior):
    evidence.mkdir()
    write(evidence/"tolerances.json",LIMITS)
    result = json.loads((prior/"isolation.json").read_text())
    result["tcp_baseline"] = json.loads((prior/"transport-baseline.json").read_text())["tcp"]
    tcp_rate = json.loads((prior/"rate.json").read_text())
    result["rate"], result["rate_stats"] = tcp_rate["flow"], tcp_rate["qdiscs"]
    write(evidence/"prior-input.json", {"sha256": {name: hashlib.sha256((prior/name).read_bytes()).hexdigest()
          for name in ("isolation.json","transport-baseline.json","rate.json")}})
    try:
        udp_transport(lab,result,evidence)
        deployment = {}
        owners = lab.owners()
        for role in ("edge1","edge2"):
            conf = docker("exec",owners["ids"][role],"nginx","-T")
            relevant = [line.strip() for line in conf.splitlines() if any(item in line
                  for item in ("set $edge_origin","set $probe_origin","keepalive ","keepalive_timeout","server origin:"))]
            assert 'set $edge_origin "http://origin";' in relevant
            assert 'set $probe_origin "http://origin";' in relevant
            deployment[role] = relevant
        for role in ("origin","edge1","edge2","generator"):
            routes = lab.helper_exec(owners["helpers"][role],"ip","-j","route","show")
            assert all(row.get("dst")!="default" for row in json.loads(routes))
            deployment[role+"-routes"] = json.loads(routes)
        write(evidence/"effective-upstreams.json",deployment)
        with applied(lab,"generator-cancel-with-traffic",link="edge-01-origin",delay_ms=25):
            result["generator"] = generator(lab,fixture)
            result["controller"] = request(8090,"/api/edges",{"X-MiniCDN-Control":"1"},decode=True)
            write(evidence/"controller-cancel.json", {"generator":result["generator"],"controller":result["controller"]})
        summary(result,evidence)
        write(evidence/"resources.json",cpu_sample(lab.owners()))
    finally:
        write(evidence/"restored-qdiscs.json",lab.verify())



def summary(result,evidence):
    base = result["baseline"]
    deltas = {case: {path: new["median_ms"]-base[path]["median_ms"] for path,new in result[case].items()}
              for case in ("client-edge-01","edge-01-origin","restored")}
    delay = all(abs(delta-(50 if path==target else 0)) <= (8 if path==target else 6)
                for case,target in (("client-edge-01","generator-edge1"),("edge-01-origin","edge1-origin"),
                                    ("restored",None)) for path,delta in deltas[case].items())
    rate = elapsed_body(result["rate"])
    before = elapsed_body(result["tcp_baseline"])
    jitter = udp_metrics(result["jitter"])
    loss = udp_metrics(result["loss"])
    udp_base = udp_metrics(result["udp_baseline"])
    gates = {"rtt_pass":delay,
             "rate_pass":LIMITS["rate_mbps"][0]<=rate<=LIMITS["rate_mbps"][1] and before>6,
             "jitter_pass":5<=jitter["one_way_std_ms"]<=15 and 32<=jitter["one_way_median_ms"]<=48,
             "loss_pass":.35<=loss["loss_pct"]<=1.65 and udp_base["loss_pct"]<=.1}
    write(evidence/"summary.json", {"rtt_median_delta_ms":deltas, **gates,
          "tcp_rate_mbps":rate, "tcp_baseline_mbps":before,
          "udp_baseline":udp_base,"jitter":jitter,"loss":loss,
          "upstream_cache":result["hls_degraded"],
          "admin_statuses":[result[name] for name in ("baseline_admin","client-edge-01_admin","edge-01-origin_admin","restored_admin")],
          "generator":result["generator"]})


if __name__ == "__main__":
    for sig in (signal.SIGINT,signal.SIGTERM,signal.SIGHUP):
        signal.signal(sig,cancel)
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("work","fixture","evidence"):
        parser.add_argument(field,type=Path)
    parser.add_argument("--repeat-udp",type=Path)
    args = parser.parse_args()
    lab=Lab(args.work)
    if args.repeat_udp:
        repeat_udp(lab,args.fixture,args.evidence,args.repeat_udp)
    else:
        main(lab,args.fixture,args.evidence)
