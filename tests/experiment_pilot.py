"""Quatro pilotos curtos e controle concorrente no mesmo laboratório isolado."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen

root = Path(sys.argv[1])
out = Path(sys.argv[2])
base = "http://127.0.0.1:8090"
HEADERS = {"X-MiniCDN-Control": "1", "Content-Type": "application/json"}


def call(path, data=None, code=200, headers=None):
    request = Request(base + path, data=None if data is None else json.dumps(data).encode(),
                      headers={**HEADERS, **(headers or {})})
    try:
        with urlopen(request, timeout=6) as response:
            status, result = response.status, response.read()
    except HTTPError as exc:
        status, result = exc.code, exc.read()
    assert status == code, (path, code, status, result[:1200])
    return json.loads(result)


def await_value(make, predicate, seconds=80):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        value = make()
        if predicate(value):
            return value
        time.sleep(.15)
    raise TimeoutError("Prazo do teste local.")


def command(data):
    receipt = call("/api/lab/commands", data, code=202)["receipt"]
    return await_value(lambda: call(f"/api/lab/receipts/{receipt}"), lambda x:x["status"] != "pending", seconds=45)


def state(run):
    return call("/api/lab/runs/" + run)


def terminal(run):
    return await_value(lambda: state(run), lambda x:x["state"] in ("completed","cancelled","failed"), seconds=120)


def submit(doc):
    ticket = command({"op":"submit","scenario":doc})
    assert ticket["status"] == "accepted", ticket
    return ticket["result"]["id"]


def spec(label):
    return json.loads(Path(f"scenarios/experiments/{label}.json").read_text())


def pilot():
    await_value(lambda: call("/api/lab"), lambda row: row["online"])
    call("/api/lab", code=403, headers={"Origin":"http://outside.invalid"})
    call("/api/lab", code=403, headers={"Host":"outside.invalid"})
    call("/api/lab", code=403, headers={"X-MiniCDN-Control":"0"})
    call("/api/lab/commands", {"op":"exec","run_id":"0"*24}, code=422)
    call("/api/lab/scenario", {**spec("A"),"environment":"remote"}, code=422)
    call("/api/lab/scenario", {**spec("A"),"remote_authorized":True}, code=422)
    external = spec("C")
    external["load"]["groups"][0]["destination"] = "https://outside.invalid"
    call("/api/lab/scenario", external, code=422)
    above = spec("C")
    above["load"]["global_limits"]["clients"] = 50
    call("/api/lab/scenario", above, code=422)
    baseline = None
    runs = {}
    for letter in "ABCD":
        doc = spec(letter)
        if baseline:
            doc["baseline_id"] = baseline
        normalized = call("/api/lab/scenario", doc)["scenario"]
        run = submit(normalized)
        print(letter, run, flush=True)
        if not baseline:
            baseline = run
            duplicate = command({"op":"submit","scenario":doc})
            assert duplicate["status"] == "rejected", duplicate
        final = terminal(run)
        (out/(letter+".json")).write_text(json.dumps(final, indent=2)+"\n")
        assert final["state"] == "completed", final
        assert final["cache_restored"]
        runs[letter]=final
    keys = {r["rounds"][0]["attribution"]["comparison_key"] for r in runs.values()}
    assert len(keys) == 1 and None not in keys
    assert runs["D"]["rounds"][0]["offload"]["requests"] == 100
    assert all(runs[key]["rounds"][0]["attribution"]["cache_observed_expected"] for key in "BCD")
    print("A/B/C/D completos com o mesmo trace, namespaces distintos e atribuição dos logs.", flush=True)


if __name__ == "__main__":
    pilot()
