"""Coordena reprodução real em laboratório. Cada condição usa novo perfil Chrome."""
from hashlib import sha256
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import uuid

from lab.contract import read_json, write_json
from experiment import Runner
from experiment_docker import PORTS
from experiment_records import server_logs, utc

ROOT = Path(__file__).resolve().parents[2]
BROWSER_ORIGIN = "http://127.0.0.1:8090"


def browser_command():
    node = os.environ["EXPERIMENT_NODE"]
    temp = Path(tempfile.mkdtemp(prefix="minicdn-047-chrome.", dir=os.environ.get("EXPERIMENT_BROWSER_TMP")))
    shutil.copyfile(ROOT/"tests/experiment-browser.cjs", temp/"experiment-browser.cjs")
    script = temp/"player.cjs"
    shutil.copyfile(ROOT/"scripts/benchmarks/player.cjs", script)
    env = os.environ.copy()
    if node.endswith(".exe"):
        env["WSLENV"] = ":".join(filter(None, (env.get("WSLENV"), "EXPERIMENT_CHROME")))
        script = subprocess.check_output(["wslpath", "-w", str(script)], text=True, timeout=5).strip()
    return [node, str(script)], env


def warm_fixed(paths, objects, *, methods=("GET","HEAD")):
    warm = []
    for method in methods:
        for path in paths:
            want = objects[path]
            check = sha256()
            client = HTTPConnection("127.0.0.1", PORTS["edge-01"], timeout=4)
            try:
                client.request(method, path, headers={"Origin": BROWSER_ORIGIN})
                response = client.getresponse()
                size = 0
                while block := response.read(16384):
                    check.update(block)
                    size += len(block)
                    if size > want["bytes"]:
                        raise RuntimeError("Corpo excedeu o tamanho do manifesto.")
                state = response.getheader("X-Cache-Status")
                vary = response.getheader("Vary")
                warm.append({"utc": utc(), "id": response.getheader("X-Request-ID"), "method": method,
                             "path": path, "cache": state, "bytes": size, "status": response.status,
                             "origin": BROWSER_ORIGIN, "vary": vary,
                             "phase": "post-reload-verify" if methods==("HEAD",) else "warm"})
                assert response.status == 200 and (method,state) in (("HEAD","HIT"),("GET","MISS"))
                assert "origin" in vary.lower() and response.getheader("Access-Control-Allow-Origin")==BROWSER_ORIGIN
                if method == "GET":
                    assert size == want["bytes"] and check.hexdigest() == want["sha256"]
            finally:
                client.close()
    return warm

def play(command, condition, mid, source, stream, err, env):
    process = subprocess.Popen(["timeout","-k","8s","92s",*command,condition,mid,source],
                               stdout=stream, stderr=err, env=env, start_new_session=True)
    try:
        return process.wait(timeout=105)
    finally:
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGTERM)
            try:
                process.wait(timeout=12)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
                process.wait(timeout=5)


def exit_on_signal(signum, _frame):
    raise SystemExit(128+signum)


def run(workspace, protocol, output, *, repair=False):
    if repair:
        previous=output
        output=output.with_name("qoe-repair")
    output.mkdir()
    runner = Runner(workspace)
    runner.inventory = runner.docker.verify()
    plan = read_json(protocol)
    manifest = read_json(runner.fixture/"media-manifest.json")
    assert sha256((runner.fixture/"media-manifest.json").read_bytes()).hexdigest() == plan["media_manifest_sha256"]
    rows=plan["browser"]
    if repair:
        rows=[]
        for i,row in enumerate(plan["browser"],1):
            slot=f'{i:02}-{row["condition"]}'
            part=previous/slot
            result=read_json(part/"exit.json",{})
            log=part/"browser.stderr"
            diagnostic=log.read_text() if log.exists() else ""
            export=part/"browser.json"
            if result.get("status")==0:
                continue
            reason=None
            if export.is_file() and export.stat().st_size and row["condition"]=="D":
                response=read_json(export,{})
                if any(req["headers"].get("x-cache-status")=="MISS" for req in response.get("network",[])):
                    reason="a variante Vary: Origin do navegador ficou fria"
            elif not export.is_file() or not export.stat().st_size:
                if result.get("status")==124 or "Timeout CDP" in diagnostic or not result:
                    reason="prazo de aquisição CDP ou ausência de sessão exportável"
            if reason:
                rows.append({**row,"supersedes":slot,"retry_reason":reason})
        write_json(output/"revision.json",{
            "utc":utc(), "browser_origin":BROWSER_ORIGIN,
            "reason":"Aquecimento HTTP usa a variante de Origin do navegador. Chrome inicia pela URL inicial.",
            "files":{name:sha256((ROOT/"scripts/benchmarks"/name).read_bytes()).hexdigest()
                     for name in ("qoe.py","player.cjs")},
            "browser":rows})
    command, env = browser_command()
    for i, row in enumerate(rows,1):
        started = utc()
        active = read_json(workspace/"public/platform.json")
        if not active["online"] or active["active"]:
            raise RuntimeError("Workspace não está reservado para reprodução.")
        part = output / f'{i:02}-{row["condition"]}'
        part.mkdir()
        condition = row["condition"]
        mid = f"{row['media']:032x}"
        zone = "off" if condition == "B" else "lab_q_" + uuid.uuid4().hex[:12] if condition in ("C","D","ABR") else "hls"
        write_json(part/"plan.json", row)
        result = None
        try:
            cache = runner.apply_cache(zone)
            paths = sorted(path for path in manifest["objects"] if path.startswith("/videos/"+mid+"/"))
            warm = []
            if condition == "D":
                warm = warm_fixed(paths, manifest["objects"])
                write_json(part/"warm.json", warm)
            write_json(part/"config.json", {"cache": cache, "connections": runner.reset_connection_pools(lambda: None)})
            if condition == "D":
                warm.extend(warm_fixed(paths, manifest["objects"], methods=("HEAD",)))
                write_json(part/"warm.json", warm)
            with (part/"browser.json").open("w") as stream, (part/"browser.stderr").open("w") as err:
                result = play(command, condition, mid, row["source"], stream, err, env)
        finally:
            write_json(part/"exit.json", {"status": result, "started_utc": started, "ended_utc": utc()})
            # Atribuição pode ser refeita com X-Request-ID dos objetos no Chrome.
            server_logs(runner.docker, started, part)
            runner.apply_cache("hls")
        print(utc(), row, "exit", result, flush=True)


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, exit_on_signal)
    signal.signal(signal.SIGINT, exit_on_signal)
    run(*(Path(arg) for arg in sys.argv[1:]), repair=os.environ.get("BENCHMARK_QOE_REPAIR")=="1")
