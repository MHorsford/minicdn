"""Conduz as verificações integradas usando apenas HTTP de loopback e Compose do laboratório."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

OUT = Path(sys.argv[1])
PROJECT = os.environ["CONTROLLER_PROJECT"]
BASE = "http://127.0.0.1:8090"
COMMAND = ["docker", "compose", "-p", PROJECT, "-f", "compose.loadgen.yml", "-f", "compose.controller.yml"]
HEADERS = {"X-MiniCDN-Control": "1"}
SPEC = dict(run_id="controller-validation", media_id="0"*31+"1", version="0"*30+"44", profile="fixed", seed=45)
EDGES = ("edge-01", "edge-02")


def api(path="/api/edges", method="GET", data=None, expected=200, headers=None):
    raw = None if data is None else json.dumps(data).encode()
    request = Request(BASE+path, method=method, data=raw,
                      headers={**HEADERS, **({"Content-Type": "application/json"} if raw else {}), **(headers or {})})
    try:
        with urlopen(request, timeout=3) as response:
            status, body = response.status, response.read()
    except HTTPError as error:
        status, body = error.code, error.read()
    assert status == expected, (method, path, status, body[:300], expected)
    return json.loads(body)


def dump(name, value):
    (OUT / (name + ".json")).write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n")


def until(predicate, seconds=30):
    stop = time.monotonic() + seconds
    while time.monotonic() < stop:
        try:
            data = api()
            if predicate(data):
                return data
        except (URLError, TimeoutError):
            pass
        time.sleep(.3)
    raise TimeoutError("Condição do laboratório não foi observada.")


def open_session(policy, expected=201, **fields):
    return api("/api/sessions", "POST", {**SPEC, "policy": policy, **fields}, expected)


def lease(route, suffix="", method="POST", value=None, expected=200):
    return api("/api/sessions/"+route["session_id"]+suffix, method, value, expected)


def close(route):
    lease(route, method="DELETE")


def compose(*args):
    return subprocess.run(COMMAND + list(args), text=True, capture_output=True, check=True, timeout=85)


def health(edge):
    return lambda snap: snap["edges"][0]["process"]["state"] == edge


def routing_validation():
    ready = until(lambda snap: all(edge["delivery"]["state"] == "up" and edge["nginx"] for edge in snap["edges"]))
    dump("ready", ready)
    api(headers={"Host": "unexpected.invalid"}, expected=403)
    api(headers={"Origin": "http://unexpected.invalid"}, expected=403)
    api(headers={"Sec-Fetch-Site": "cross-site"}, expected=403)
    api(headers={"X-MiniCDN-Control": "0"}, expected=403)
    open_session("manual", 422, target="https://unexpected.invalid")
    open_session("adaptive", 409, version="3" * 32)
    cases = {}
    for policy in ("manual", "random", "round-robin", "least-latency", "least-load", "adaptive"):
        route = open_session(policy, **({"target":"edge-01"} if policy == "manual" else {}))
        cases[policy] = route
        assert route["base_url"] in ("http://127.0.0.1:47181", "http://127.0.0.1:47182")
        close(route)
    dump("policies", cases)
    # HTTP concorrente sem tráfego de mídia. Cada reserva já precisa contar na próxima decisão.
    with ThreadPoolExecutor(max_workers=8) as pool:
        routes = list(pool.map(lambda _: open_session("least-load"), range(8)))
    snapshot = api()
    assert [edge["sessions"]["reserved"] for edge in snapshot["edges"]] == [4, 4]
    dump("parallel-reservations", snapshot)
    for route in routes:
        close(route)


def uneven():
    task = subprocess.Popen(COMMAND + ["exec", "-T", "generator", "python", "-m", "loadgen",
                                       "run", "scenarios/controller.json", "--run-id", "controller-mixed"],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        snap = until(lambda data: (
            any(row["run_id"] == "controller-mixed" and row["policy"] == "least-load"
                for row in data["decisions"])
            and all(edge["generator"]["probe_n"] for edge in data["edges"])
            and any((edge["media"] or {}).get("n", 0) for edge in data["edges"])
        ))
        dump("mixed-observed", snap)
        names = compose("ps", "-q", "portal", "generator", "edge1", "edge2").stdout.splitlines()
        stats = subprocess.run(["docker", "stats", "--no-stream", "--format", "{{.Name}} {{.CPUPerc}} {{.MemUsage}}", *names],
                               capture_output=True, text=True, timeout=20, check=True)
        (OUT/"docker-stats.txt").write_text(stats.stdout)
        stdout, stderr = task.communicate(timeout=25)
        (OUT/"generator.txt").write_text(stdout+stderr)
        assert task.returncode == 0
    finally:
        if task.poll() is None:
            # A etapa externa também encerra o contêiner e as tarefas internas.
            task.terminate()
            task.wait(timeout=8)
    final = api()
    dump("mixed-final", final)
    decisions = [row for row in final["decisions"] if row["run_id"] == "controller-mixed"]
    automatic = [row for row in decisions if row["policy"] == "least-load"]
    manual = [row for row in decisions if row["policy"] == "manual"]
    assert len(automatic) == 3 and len(manual) == 4, decisions
    assert all(row["edge_id"] == "edge-02" for row in automatic), automatic
    assert all(row["edge_id"] == "edge-01" for row in manual), manual
    assert any((edge["media"] or {}).get("n",0)>0 for edge in snap["edges"]), snap


def recovery():
    edge2 = open_session("manual", target="edge-02")
    auto = open_session("least-load")
    assert auto["edge_id"] == "edge-01"
    manual = open_session("manual", target="edge-01")
    lease(auto, "/heartbeat", value={"state":"active"})
    lease(auto, "/reassign", value={"decision_id":auto["decision_id"]}, expected=409)
    lease(auto, "/metrics", value={"samples":[]}, expected=422)
    compose("stop", "-t", "3", "edge1")
    failed = until(health("down"))
    dump("edge-down", failed)
    lease(auto, "/heartbeat", value={"state":"paused"})
    open_session("manual", 503, target="edge-01")
    lease(manual, "/reassign", value={"decision_id":manual["decision_id"]}, expected=409)
    new = open_session("least-load")
    assert new["edge_id"] == "edge-02"
    close(new)
    moved = lease(auto, "/reassign", value={"decision_id":auto["decision_id"]})
    dump("failover", moved)
    assert moved["edge_id"] == "edge-02" and moved["session_id"] == auto["session_id"]
    assert moved["manifest_path"] == auto["manifest_path"]
    lease(moved, "/reassign", value={"decision_id":moved["decision_id"]}, expected=409)
    compose("start", "edge1")
    restoration = until(health("up"))
    assert restoration["edges"][0]["process"]["successes"] >= 2
    dump("reintegrated", restoration)
    for route in (edge2, manual, moved):
        close(route)
        close(route)
    # Sem heartbeat, a sessão expira mesmo com o Edge saudável.
    abandoned = open_session("least-load")
    empty = until(lambda snap: not any(sum(edge["sessions"].values()) for edge in snap["edges"]), seconds=25)
    lease(abandoned, "/heartbeat", value={"state":"active"}, expected=410)
    dump("expired", empty)
    compose("stop", "-t", "3", "origin")
    no_media = until(lambda snap: all(
        edge["process"]["state"] == "up" and edge["delivery"]["state"] == "down"
        for edge in snap["edges"]
    ))
    absent = open_session("adaptive", 503)
    dump("origin-blocked", {"snapshot": no_media, "decision": absent})
    compose("start", "origin")
    until(lambda snap: all(edge["delivery"]["state"] == "up" for edge in snap["edges"]))


if __name__ == "__main__":
    routing_validation()
    uneven()
    recovery()
    print("Políticas, concorrência, carga real desigual, afinidade, falha, reintegração, TTL e rota única confirmados.")
