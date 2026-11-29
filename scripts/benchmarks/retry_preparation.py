"""Repete uma vez apenas runs sem demanda por timeout de preparação."""
import argparse
import json
from pathlib import Path
import signal
import subprocess
import time

from campaign import ROOT, await_until, command_output, git, read_json, run, source_hashes
from experiment_records import utc


def replays(workspace, directory, protocol):
    index = {item["sequence"]: item for item in map(json.loads,(directory/"index.jsonl").read_text().splitlines())}
    repeat = []
    for planned in protocol["matrix"]:
        old = index.get(planned["sequence"])
        if not old or old["state"] != "failed" or old.get("reason") != "timed out" or not old.get("run_id"):
            continue
        saved = workspace/"public"/"runs"/old["run_id"]
        phase = read_json(saved/"events.json",[])
        if not any(event.get("state")=="warming" for event in phase):
            continue
        if any(event.get("state")=="running" for event in phase):
            continue
        if read_json(saved/"r1"/"attribution.json",{}).get("demand_start_utc"):
            continue
        repeat.append(dict(planned, supersedes=old["run_id"], retry_reason="timeout de warm-up antes da demanda"))
    return repeat


def on_signal(_signal,_frame):
    raise KeyboardInterrupt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workspace",type=Path)
    parser.add_argument("campaign",type=Path)
    parser.add_argument("output",type=Path)
    a=parser.parse_args()
    plan=read_json(a.campaign/"protocol.json")
    now=source_hashes()
    qos_browser={"scripts/benchmarks/player.cjs","scripts/benchmarks/qoe.py"}
    if any(now.get(name)!=value for name,value in plan["code"].items() if name not in qos_browser):
        raise ValueError("As fontes do protocolo de demanda HTTP mudaram.")
    rows=replays(a.workspace,a.campaign,plan)
    print(utc(), git("rev-parse","HEAD"), "sequências para correção de preparação", [row["sequence"] for row in rows],flush=True)
    if not rows:
        return
    for network, expected in (("minicdn-loadgen-044_lab","true 0"),("minicdn-controller-ingress","false 0")):
        if command_output("docker","network","inspect",network,"--format",
                          "{{.Internal}} {{len .Containers}}") != expected:
            raise RuntimeError("Rede do laboratório em uso ou fora do perímetro.")
    a.output.mkdir()
    signal.signal(signal.SIGTERM,on_signal)
    signal.signal(signal.SIGINT,on_signal)
    process=subprocess.Popen(["python3","scripts/experiment.py","serve",str(a.workspace),"--no-build"],cwd=ROOT)
    try:
        def ready():
            if process.poll() is not None:
                raise RuntimeError("Runner encerrou antes de iniciar.")
            return read_json(a.workspace/"public"/"platform.json",{})
        await_until(ready,lambda x:x.get("online") and time.time()-x["heartbeat"]<4,180)
        run(a.workspace,a.output,plan,rows)
    finally:
        process.terminate()
        process.wait(timeout=70)


if __name__ == "__main__":
    main()
