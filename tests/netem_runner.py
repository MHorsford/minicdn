"""Pilotos locais 05.2. Um Runner, um workspace, sem destinos públicos."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from copy import deepcopy
from hashlib import sha256
import http.client
import json
import os
from pathlib import Path
import re
import signal
import shutil
import subprocess
import sys
import tempfile
import time

from netem_calibration import Lab, elapsed_body, flow, request

ROOT = Path(__file__).resolve().parents[1]
CLI = (sys.executable, str(ROOT / "scripts/experiment.py"))
PORTS = {"origin": 47080, "edge1": 47181, "edge2": 47182}
VERSION = f"{82:032x}"


def write(path, value):
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2)+"\n")


def read(path):
    return json.loads(path.read_text())


def wait(test, seconds):
    until = time.monotonic()+seconds
    while time.monotonic()<until:
        value = test()
        if value:
            return value
        time.sleep(.2)
    raise TimeoutError("Prazo do piloto esgotado.")


def api(path, data=None):
    conn = http.client.HTTPConnection("127.0.0.1",8090,timeout=5)
    try:
        conn.request("GET" if data is None else "POST","/api/lab"+path,
                     body=None if data is None else json.dumps(data),
                     headers={"X-MiniCDN-Control":"1","Content-Type":"application/json"})
        r = conn.getresponse()
        return r.status,json.loads(r.read())
    finally:
        conn.close()


def profile(link, offset, duration, *, direction="both", rate=None, delay=0):
    return {"schema_version":1,"link":link,"direction":direction,"rate_mbps":rate,"delay_ms":delay,
            "jitter_ms":0,"loss_pct":0,"distribution":"uniform","queue_packets":1000,
            "duration_s":duration,"offset_s":offset,"seed":None}


def scenario(name,condition="C",*,mode="scientific",plan=(),duration=22,browser=False,clients=2,
             destination="edge-01",version=VERSION,offset=0):
    return {"schema_version":2,"environment":"local","condition":condition,"mode":mode,"browser":browser,
        "network_plan":list(plan),"load":{"schema_version":1,"name":name,"seed":52,"retries":0,
        "timeout_s":6,"global_limits":{"clients":clients,"connections":clients,"rps":8,"mib":12,"duration_s":duration},
        "groups":[{"id":"single","clients":clients,"workload":"saturation","offset_s":offset,"duration_s":10,
        "destination":destination,"policy":"least-latency","max_requests":5 if destination=="automatic" else 4,
        "assets":[{"media_id":f"{1:032x}","version":version,"profile":"fixed"}]}]}}


class Pilots:
    def __init__(self, workspace, fixture, evidence):
        self.ws,self.fixture,self.evidence = workspace,fixture,evidence
        self.runs = {}
        self.proc = None

    def execute(self,*args,timeout=90):
        return subprocess.check_output([*CLI,*map(str,args)],cwd=ROOT,timeout=timeout,stdin=subprocess.DEVNULL,text=True)

    def start(self, tag, *flags, fault=False):
        out = self.evidence / f"runner-{tag}.txt"
        call = [*CLI, "serve", str(self.ws), "--netem", *flags]
        if fault:
            source = """
import runpy,sys
from pathlib import Path
sys.path.insert(0,str(Path(sys.argv[1]).parent))
from netem.lab import Lab
original=Lab.tc
def inject(self,dev,*args):
    if dev["address"]=="10.229.44.2" and args[:2]==("qdisc","add") and "netem" in args:
        raise RuntimeError("Falha dirigida no segundo endpoint.")
    return original(self,dev,*args)
Lab.tc=inject
sys.argv=sys.argv[1:]
runpy.run_path(sys.argv[0],run_name="__main__")
"""
            call = [sys.executable, "-c", source, *call[1:]]
        with out.open("w") as log:
            self.proc = subprocess.Popen(call,cwd=ROOT,
                                         stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT)
        def ready():
            if self.proc.poll() is not None:
                raise RuntimeError(out.read_text())
            return "Laboratório local" in out.read_text()
        wait(ready,290)

    def stop(self, mark=signal.SIGTERM):
        if self.proc and self.proc.poll() is None:
            self.proc.send_signal(mark)
            self.proc.wait(timeout=150)

    def runpath(self, ident):
        return self.ws/"public"/"runs"/ident

    def submit(self, spec, *, through_api=False):
        name = spec["load"]["name"]
        path = self.evidence/(name+".scenario.json")
        write(path,spec)
        if through_api:
            code, validated = api("/scenario",spec)
            assert code==200 and validated["scenario"]["network_plan"]==spec["network_plan"],validated
            _, body = api("/commands",{"op":"submit","scenario":validated["scenario"]})
            receipt = wait(lambda: settled(body["receipt"]),40)
        else:
            receipt = json.loads(self.execute("submit", self.ws,path))
        assert receipt["status"]=="accepted",receipt
        ident = receipt["result"]["id"]
        self.runs[name]=ident
        write(self.evidence/"index.json",self.runs)
        return ident

    def state(self, ident):
        return read(self.runpath(ident)/"state.json")

    def running(self, ident):
        def test():
            view = self.state(ident)
            if view["state"] in ("failed","cancelled","completed"):
                raise RuntimeError("Piloto encerrou antes da janela: "+str(view.get("reason")))
            return view if view["state"]=="running" else None
        return wait(test,90)

    def ended(self, ident, expected="completed"):
        status=wait(lambda: terminal(self.state(ident)),130)
        write(self.evidence/f"{status['name']}.terminal.json",status)
        assert status["state"]==expected,status.get("reason")
        assert status["network_restored"] and status["cache_restored"],status
        return status

    def reverse(self, name, link, source, target, dest):
        point={"edge1":"edge-01","origin":"origin"}[dest]
        ident=self.submit(scenario(name,condition="A" if dest=="origin" else "C",
                                   mode="exploratory",destination=point,clients=1,duration=23,offset=14,
                                   plan=[profile(link,0,20,direction="reverse",rate=5)]))
        state=self.running(ident)
        assert state["network"]["state"]=="verified"
        project=read(self.ws/"workspace.json")["project"]
        lab=Lab(self.ws/"netem",project=project)
        data=flow(lab,"tcp",source=source,target=target)
        measured=elapsed_body(data)
        assert 4<=measured<=5.3,measured
        uri=f"/videos/{2:032x}/{VERSION}/720p/segment00000.ts"
        hls=request(PORTS[dest],uri)
        digest=sha256((self.fixture/"public"/uri[1:]).read_bytes()).hexdigest()
        assert hls["status"]==200 and hls["sha256"]==digest
        gathered={"tcp":data,"mbps":measured,"hls":hls,"source":source,"target":target}
        if dest=="edge1" and source=="edge1":
            begin=time.monotonic()
            with ThreadPoolExecutor(max_workers=2) as pool:
                downloads=list(pool.map(lambda _:request(PORTS[dest],uri),(0,1)))
            bps=sum(row["bytes"] for row in downloads)*8/(time.monotonic()-begin)/1e6
            gathered.update(shared_mbps=bps,shared=downloads)
            assert all(row["sha256"]==digest for row in downloads) and 3.5<=bps<=5.4,bps
        status=self.ended(ident)
        evidence=read(self.runpath(ident)/"r1/network.json")
        record=next(event for event in evidence["events"] if event["event"]=="restored")
        assert set(record["counters"])=={source}
        netem=next(q for q in record["counters"][source]["qdiscs"] if q["kind"]=="netem")
        assert netem["bytes"]>data["receiver"]["received_bytes"]+hls["bytes"]
        gathered.update(netem_counter=netem,verified_kernel=state["network"],restored=status["network_restored"])
        write(self.evidence/(name+".calibration.json"),gathered)

    def browser(self):
        runtime = chrome_runtime()
        plan=[profile("client-edge-01",0,9),
              profile("client-edge-01",9,13,direction="reverse",rate=1),
              profile("client-edge-01",28,12,direction="reverse",rate=2),
              profile("client-edge-01",52,8)]
        ident=self.submit(scenario("browser-timeline",mode="exploratory",browser=True,duration=78,offset=17,
                                   destination="automatic",clients=1,plan=plan),through_api=True)
        chrome(ident,self.evidence, runtime)
        status=self.ended(ident)
        raw=read(self.runpath(ident)/"r1/network.json")
        assert raw["complete"] and [row["profile"]["rate_mbps"] for row in raw["applied"]]==[None,1,2,None]
        assert any(row["summary"] for row in status["rounds"])
        observed=wait(lambda: read(self.runpath(ident)/"browser.json") if (self.runpath(ident)/"browser.json").exists() else None,8)
        assert observed[0]["metrics"]["first_frame_ms"] and observed[0]["series"]

    def baseline(self):
        spec=scenario("baseline-legacy",condition="A",destination="origin",duration=15)
        spec["schema_version"]=1
        self.ended(self.submit(spec))
        return spec

    def automatic(self):
        spec=scenario("automatic-route",mode="exploratory",duration=43,offset=14,clients=1,
                      destination="automatic",plan=[profile("client-edge-01",0,36,delay=65)])
        run=self.submit(spec)
        self.ended(run)
        raw=read(self.runpath(run)/"r1/controller.json")
        part=self.runpath(run)/"r1"
        observed=[sample for view in raw if (sample:=view.get("edges"))]
        assert observed
        recent=[sample for sample in observed if all(x["generator"]["latency_ms"] is not None for x in sample)]
        assert recent, "Controller sem amostras do caminho do gerador."
        attempts=[json.loads(x) for x in (part/"requests.jsonl").read_text().splitlines()]
        demand=[row for row in attempts if row.get("phase")=="demand" and row.get("requested")]
        assert demand and all(row["destination"] in ("edge-01","edge-02") for row in demand)
        write(self.evidence/"automatic-observed.json",{"samples":recent,
              "destinations":[row["destination"] for row in demand]})

    def operations(self):
        spec=scenario("explore-cancel",mode="exploratory",browser=True,duration=50,offset=18,clients=1,
                      plan=[profile("client-edge-01",0,35,delay=25)])
        run=self.submit(spec,through_api=True)
        self.running(run)
        _, message=api("/commands",{"op":"network-reset","run_id":run})
        assert wait(lambda: settled(message["receipt"]),10)["status"]=="accepted"
        wait(lambda: self.state(run).get("network",{}).get("state")=="baseline",15)
        body=profile("client-edge-01",0,15,delay=25)
        path=self.evidence/"manual-profile.json"
        write(path,body)
        self.execute("network", self.ws,run,"apply",path)
        wait(lambda: self.state(run).get("network",{}).get("state")=="verified",15)
        _,message=api("/commands",{"op":"cancel","run_id":run})
        assert wait(lambda: settled(message["receipt"]),10)["status"]=="accepted"
        self.ended(run,"cancelled")

    def partial(self):
        spec=scenario("partial-netem",plan=[profile("edge-01-origin",0,10,delay=25)])
        ident=self.submit(spec)
        observed=self.ended(ident,"failed")
        data=read(self.runpath(ident)/"r1/network.json")
        assert "Falha dirigida" in observed["reason"] and not data["complete"] and data["restored"]

    def cache_warm(self):
        spec=scenario("warm-then-shape","D",plan=[profile("edge-01-origin",0,11,delay=25)])
        ident=self.submit(spec)
        state=self.ended(ident)
        part=self.runpath(ident)/"r1"
        network,warm=(read(part/name) for name in ("network.json","warm.json"))
        assert max(row["utc"] for row in warm)<network["applied"][0]["started"]["utc"]
        assert state["rounds"][0]["attribution"]["cache_observed_expected"] is True
        assert state["rounds"][0]["offload"] is None

    def routing(self):
        spec=scenario("routing-legacy","R",clients=2,duration=20)
        spec["schema_version"]=1
        static=spec["load"]["groups"][0]
        static["clients"]=1
        auto=deepcopy(static)
        auto.update(id="auto",destination="automatic",offset_s=1,policy="round-robin")
        spec["load"]["groups"].append(auto)
        self.ended(self.submit(spec))

    def ack_path(self):
        ident=self.submit(scenario("ack-both",mode="exploratory",clients=1,offset=18,duration=23,
                                   plan=[profile("client-edge-01",0,20,rate=5)]))
        self.running(ident)
        lab=Lab(self.ws/"netem",project=read(self.ws/"workspace.json")["project"])
        result=flow(lab,"tcp",source="edge1",target="generator")
        # O gerador virtual ainda não iniciou. Sua fila vê o retorno do fluxo TCP,
        # inclusive ACK/SYN/FIN, e não o payload que saiu do Edge.
        device=lab.identity("generator")
        queues=[item for item in lab.qdiscs(device) if item["kind"]=="netem"]
        measured=elapsed_body(result)
        assert len(queues)==1 and 0<queues[0]["bytes"]<2_800_000
        assert 3.6<=measured<=5.3,measured
        self.ended(ident)
        write(self.evidence/"ack-both.calibration.json",{"tcp":result,"mbps":measured,
              "generator_returning_queue":queues[0]})

    def interruption(self, mark):
        spec=scenario("runner-"+mark.name.lower(),mode="exploratory",browser=True,duration=80,
                      plan=[profile("client-edge-01",0,70,delay=25)],clients=1)
        run=self.submit(spec)
        self.running(run)
        self.stop(mark)
        if mark==signal.SIGKILL:
            assert (self.ws/"netem/profile.json").is_file()
            self.start("recovered","--recover","--no-build")
            self.ended(run,"failed")
            assert not (self.ws/"netem/profile.json").exists()
        else:
            self.ended(run,"cancelled")


def settled(token):
    code,row=api("/receipts/"+token)
    return row if code==200 and row["status"]!="pending" else None


def terminal(view):
    return view if view["state"] in ("completed","cancelled","failed") else None


def chrome_runtime():
    exe=shutil.which("node.exe")
    chrome=Path("/mnt/c/Program Files/Google/Chrome/Application/chrome.exe")
    temp=os.environ.get("EXPERIMENT_BROWSER_TMP")
    if not exe or not chrome.is_file() or not temp:
        raise RuntimeError("Configure EXPERIMENT_BROWSER_TMP para um diretório Windows montado no WSL.")
    def convert(path):
        return subprocess.check_output(["wslpath","-w",str(path)],stdin=subprocess.DEVNULL,
                                       text=True,timeout=10).strip()
    folder=Path(tempfile.mkdtemp(prefix="minicdn-052-node-",dir=temp))
    for name in ("experiment-browser.cjs","netem_runner_browser.cjs"):
        shutil.copy(ROOT/"tests"/name,folder/name)
    env={**os.environ,"EXPERIMENT_CHROME":convert(chrome),
         "WSLENV":":".join(filter(None,(os.environ.get("WSLENV"),"EXPERIMENT_CHROME")))}
    subprocess.run([exe,"--version"], stdin=subprocess.DEVNULL, check=True, timeout=80)
    return exe,convert(folder/"netem_runner_browser.cjs"),env


def chrome(run,evidence,runtime,*,interface_only=False):
    exe,driver,env=runtime
    with (evidence/"chrome.jsonl").open("w") as out, (evidence/"chrome.txt").open("w") as err:
        subprocess.run([exe,driver,run,"interface" if interface_only else "full"],stdin=subprocess.DEVNULL,
                       stdout=out,stderr=err,timeout=247,check=True,env=env)


def main(pilots, stage, archived):
    if stage=="interface":
        if not archived:
            raise ValueError("Informe --archived para retestar apenas a interface.")
        runtime = chrome_runtime()
        try:
            pilots.start("interface","--no-build")
            assert pilots.state(archived)["state"]=="completed"
            chrome(archived,pilots.evidence,runtime,interface_only=True)
            pilots.automatic()
            pilots.operations()
        finally:
            pilots.stop()
        return
    tag="integration"
    pilots.execute("init",pilots.ws,"--fixture",pilots.fixture)
    try:
        pilots.start(tag,fault=stage=="recovery")
        raw=pilots.baseline()
        legacy=deepcopy(raw)
        legacy["network_plan"]=[{"link":"client-edge-01","at_s":0,"mbps":5}]
        assert api("/scenario",legacy)[0]==422
        code,_=api("/scenario",scenario("overlap",plan=[profile("client-edge-01",0,10),profile("client-edge-01",5,13)]))
        assert code==422
        caps=api("")[1]["netem"]
        write(pilots.evidence/"capabilities.json",caps)
        if not caps["seed_supported"]:
            lost=profile("client-edge-01",0,10)
            lost.update(seed=52,loss_pct=1)
            assert api("/scenario",scenario("unsupported-seed",plan=[lost]))[0]==422
        if stage=="delivery":
            pilots.cache_warm()
            pilots.routing()
            for name, link, sender, receiver, dest in (
                ("edge-to-client","client-edge-01","edge1","generator","edge1"),
                ("origin-to-edge","edge-01-origin","origin","edge1","edge1"),
                ("origin-to-client","client-origin","origin","generator","origin"),
            ):
                pilots.reverse(name,link,sender,receiver,dest)
        if stage=="browser":
            pilots.browser()
            pilots.automatic()
            pilots.operations()
        if stage=="recovery":
            pilots.ack_path()
            pilots.partial()
            pilots.interruption(signal.SIGKILL)
            pilots.interruption(signal.SIGINT)
            pilots.start("term","--no-build")
            pilots.interruption(signal.SIGTERM)
    finally:
        pilots.stop()


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("workspace","fixture","evidence"):
        parser.add_argument(name,type=Path)
    parser.add_argument("stage",choices=("delivery","browser","recovery","interface"))
    parser.add_argument("--archived")
    args=parser.parse_args()
    args.evidence.mkdir()
    def abort(*_):
        raise KeyboardInterrupt
    for mark in (signal.SIGTERM,signal.SIGINT,signal.SIGHUP):
        signal.signal(mark,abort)
    main(Pilots(args.workspace,args.fixture,args.evidence),args.stage,args.archived)
