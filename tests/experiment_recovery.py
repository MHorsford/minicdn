"""Recuperação e falha de componente no projeto isolado do Runner."""
import json
from pathlib import Path
import subprocess
import sys

from experiment_pilot import await_value, call, out, root, spec, state, submit, terminal
settings = json.loads((root/"workspace.json").read_text())
project = settings["project"]
prefix = ["docker", "compose", "-p", project, "-f", "compose.loadgen.yml",
          "-f", "compose.controller.yml", "-f", "compose.experiment.yml"]


def dc_operation(action, service):
    import os
    subprocess.run(prefix+[action,service], env={**os.environ,"LOAD_FIXTURE":settings["fixture"],
                   "EXPERIMENT_ROOT":str(root)}, check=True, timeout=35, capture_output=True)


if sys.argv[3] == "component":
    dc_operation("stop", "origin")
    try:
        run = submit(spec("A"))
        end = terminal(run)
        assert end["state"] == "failed" and end["cache_restored"], end
        (out/"failed-component.json").write_text(json.dumps(end, indent=2)+"\n")
        print("Parada do Origin durante preparação: falha explícita, sem demanda.", flush=True)
    finally:
        dc_operation("start", "origin")
elif sys.argv[3] == "trigger":
    run = submit(spec("exploratory"))
    await_value(lambda: state(run), lambda row: bool((row.get("live") or {}).get("delivery")))
    (out/"interrupted-id.txt").write_text(run+"\n")
    print(run, flush=True)
else:
    run = (out/"interrupted-id.txt").read_text().strip()
    final = terminal(run)
    assert final["state"] == "failed" and final["cache_restored"] and final["active_engine"] is None, final
    artifact = root/"public"/"runs"/run/"r1"/"manifest.json"
    manifest = json.loads(artifact.read_text())
    assert manifest["active_at_close"] == 0
    (out/"recovered.json").write_text(json.dumps({"state":final,"partial_manifest":manifest},indent=2)+"\n")
    print("Crash recuperado com estado failed, cache hls e zero requisições ativas.", flush=True)
