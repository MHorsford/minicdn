"""Supervisor local dos blocos da 04.7, sobre a CLI e o Runner existentes."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import random
import shutil
import subprocess
import sys
import time
import platform

from lab.contract import read_json, send, write_json
from experiment import Runner, note
from experiment_records import utc
from corpus import VERSION

BASELINE = "1d7bb59ca45db375a316d94e090f39419bd139ec"
ACADEMIC = "4fb69f5e0040687c5827deab250da5eaad80a54e"
SEED = 470471
POLICIES = ("random", "round-robin", "least-latency", "least-load", "adaptive")
NETWORKS = ("minicdn-loadgen-044_lab", "minicdn-controller-ingress")
ROOT = Path(__file__).resolve().parents[2]


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, timeout=8, text=True).strip()


def media(n):
    return {"media_id": f"{n:032x}", "version": VERSION, "profile": "fixed"}


def group(name, count, dest, n, *, offset=0, prefetch=5, policy=None):
    result = {"id": name, "clients": count, "destination": dest, "assets": [media(n)],
              "workload": "paced", "offset_s": offset, "duration_s": 12, "prefetch_s": prefetch,
              "max_requests": 3, "arrival": "simultaneous"}
    if policy:
        result["policy"] = policy
    return result


def plan(condition, clients, repetition, policy=None):
    if condition == "R":
        groups = [group("dirigido", 6, "edge-01", 2, prefetch=1),
                  group("automatico", 4, "automatic", 2, offset=1, prefetch=1, policy=policy)]
    else:
        # Dois clientes sucessivos da mesma mídia são distribuídos por pares de Edges.
        groups = [group(f"c{i+1:02}", 1, f"edge-{1+i%2:02}", (i//2+repetition-1)%3+1)
                  for i in range(clients)]
    return {"schema_version": 1, "environment": "local", "mode": "scientific", "condition": condition,
            "repetitions": 1, "load": {"schema_version": 1, "name": f"047-{condition.lower()}-{clients}-{repetition}",
                "seed": SEED + clients*100 + repetition, "retries": 0, "timeout_s": 3,
                "global_limits": {"clients": clients, "connections": min(clients, 10), "rps": 40,
                                  "mib": 64, "duration_s": 17}, "groups": groups}}


def freeze(directory, fixture, cache_repetitions=5, routing_repetitions=3):
    rng = random.Random(SEED)
    blocks = [(clients, index) for index in range(1, cache_repetitions+1) for clients in (1, 5, 10)]
    rng.shuffle(blocks)
    rows = []
    for clients, rep in blocks:
        for cond in rng.sample(list("ABCD"), 4):
            rows.append({"block": f"cache-{clients:02}-{rep}", "clients": clients, "rep": rep,
                         "condition": cond, "scenario": plan(cond, clients, rep)})
    for rep in range(1, routing_repetitions+1):
        for policy in rng.sample(POLICIES, len(POLICIES)):
            rows.append({"block": f"route-{rep}", "clients": 10, "rep": rep, "condition": "R",
                         "policy": policy, "scenario": plan("R", 10, rep, policy)})
    for pos, row in enumerate(rows, 1):
        row["sequence"] = pos
    browser_conditions = [{"block": j, "condition": c, "media": 2, "source": "origin" if c == "A" else "edge-01"}
                          for j in range(1, 4) for c in rng.sample(list("ABCD"),4)]
    browser_conditions += [{"block": 1, "condition": "ABR", "media": 4, "source": "edge-02"}]
    protocol = {"frozen_utc": utc(), "schema": 1, "seed": SEED, "baseline": BASELINE, "academic_baseline": ACADEMIC,
                "code": source_hashes(), "media_manifest_sha256": sha256((fixture/"media-manifest.json").read_bytes()).hexdigest(),
                "unit": "run", "matrix": rows,
                "design": {"transport": "HTTP/1.1 local; DNS fixo do gerador; sem TLS ou emulação",
                           "media_pool": "Nginx troca workers após preparar cache; keepalive 8/worker e 15s",
                           "demand": "VOD 720p; manifesto e dois segmentos de 6s; prefetch 5s em A/B/C/D",
                           "routing": "controlador reiniciado por run; 6 sessões dirigidas no E01 e 4 automáticas após 1s",
                           "scope": "Blocos pareados por clientes e repetição; piloto fora da análise",
                           "size": "3 sinais sintéticos de 12s para caber no orçamento sem reduzir 5 repetições"},
                "browser": browser_conditions,
                "thresholds": {"run_timeout_s": 105, "minimum_free_gib": 3, "max_campaign_gib": 7,
                               "minimum_ram_mib": 384, "max_mib_per_run": 64, "max_attempts_per_client": 3, "max_clients": 10,
                               "failures_before_stop": 3, "max_browser_seconds": 30}}
    directory.mkdir(parents=True, exist_ok=True)
    path = directory/"protocol.json"
    if path.exists():
        raise ValueError("Protocolo já congelado.")
    write_json(path, protocol)
    (directory/"protocol.sha256").write_text(sha256(path.read_bytes()).hexdigest()+"  protocol.json\n")


def source_hashes():
    files = ["compose.loadgen.yml", "compose.controller.yml", "compose.experiment.yml",
             "edges/nginx.conf.template", "edges/15-edge.envsh", "portal/controller/config.example.json",
             "portal/lab/contract.py", "scripts/experiment.py", "scripts/experiment_records.py",
             "scripts/benchmarks/campaign.py", "scripts/benchmarks/corpus.py",
             "scripts/benchmarks/qoe.py", "scripts/benchmarks/player.cjs", "scripts/benchmarks/run.sh"]
    return {name: sha256((ROOT/name).read_bytes()).hexdigest() for name in files}


def await_until(probe, ready, seconds):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        value = probe()
        if ready(value):
            return value
        time.sleep(.25)
    raise TimeoutError("Prazo de operação do benchmark esgotado.")


def submit(workspace, scenario):
    receipt = send(workspace/"inbox", {"op": "submit", "scenario": scenario})
    path = workspace/"public"/"receipts"/f"{receipt}.json"
    posted = await_until(lambda: read_json(path, {}), lambda value: value.get("status") in {"accepted","rejected"}, 12)
    if posted["status"] != "accepted":
        raise RuntimeError(str(posted))
    return posted["result"]["id"]


def cancel(workspace, run_id):
    send(workspace/"inbox", {"op": "cancel", "run_id": run_id})


def run(workspace, directory, protocol, rows):
    directory.mkdir(parents=True, exist_ok=True)
    index = directory/"index.jsonl"
    if index.exists():
        raise ValueError("Diretório já tem resultados. Preserve-o e use outro identificador.")
    platform = workspace/"public"/"platform.json"
    rows_failed = 0
    bytes_accounted = 0
    expected_keys = {}
    runner = Runner(workspace)
    environment = {"utc": utc(), "machine": platform_machine(), "inventory": read_json(platform, {}).get("inventory"),
                   "docker": command_output("docker", "version", "--format", "{{.Server.Version}}"),
                   "compose": command_output("docker", "compose", "version", "--short"),
                   "nginx": command_output("docker", "image", "inspect", "nginx:1.30.8-alpine", "--format", "{{.Id}}"),
                   "effective_worker_configuration": runner.docker.dc("exec", "-T", "edge1", "nginx", "-T", timeout=15)
                      .stdout.splitlines()}
    environment["effective_worker_configuration"] = [line.strip() for line in environment["effective_worker_configuration"]
       if any(term in line for term in ("worker_processes", "server origin:80 resolve", "keepalive ", "keepalive_timeout",
                                         "proxy_ssl_verify on", "proxy_ssl_session_reuse on"))]
    write_json(directory/"environment.json", environment)
    for item in rows:
        started = time.monotonic()
        info = {key: value for key,value in item.items() if key != "scenario"}
        print(utc(), "início", info, flush=True)
        if shutil.disk_usage(workspace).free < protocol["thresholds"]["minimum_free_gib"]*1024**3:
            raise RuntimeError("Espaço livre abaixo do limite pré-registrado.")
        available = next(int(line.split()[1]) for line in Path("/proc/meminfo").read_text().splitlines()
                         if line.startswith("MemAvailable:"))/1024
        if available < protocol["thresholds"].get("minimum_ram_mib", 384):
            raise RuntimeError("RAM disponível abaixo do limite pré-registrado.")
        run_id = None
        try:
            await_until(lambda: read_json(platform, {}), lambda p: p.get("online") and not p.get("active"), 12)
            run_id = submit(workspace, item["scenario"])
            state_path = workspace/"public"/"runs"/run_id/"state.json"
            terminal = lambda x: x.get("state") in {"completed", "failed", "cancelled"}
            state = await_until(lambda: read_json(state_path, {}), terminal, protocol["thresholds"]["run_timeout_s"])
        except (TimeoutError, RuntimeError, OSError) as error:
            if run_id:
                cancel(workspace, run_id)
                await_until(lambda: read_json(state_path, {}), terminal, 25)
            state = {"state": "invalid", "reason": note(error), "rounds": []}
        row = state["rounds"][0] if state.get("rounds") else {}
        at = row.get("attribution") or {}
        state_name, reason = state["state"], state.get("reason")
        if state_name == "completed":
            fingerprints = (at["comparison_key"], at["placement_key"])
            fingerprint = fingerprints[0]
            comparison = expected_keys.setdefault(item["block"], fingerprint)
            if comparison != fingerprint:
                state_name, reason = "invalid", "Trace de demanda difere no bloco."
            with_edges = item["condition"] not in ("A","R")
            if with_edges and expected_keys.setdefault(item["block"]+"-placement", fingerprints[1]) != fingerprints[1]:
                state_name, reason = "invalid", "Distribuição dos grupos difere no bloco."
        if state_name != "completed":
            rows_failed += 1
        summary = row.get("summary") or {}
        origin = at.get("origin", {})
        bytes_accounted += summary.get("successful_bytes",0) + sum(origin.get(part,{}).get("bytes",0)
                                                                  for part in ("warm","preflight"))
        event = {**info, "run_id": run_id, "state": state_name, "reason": reason, "utc": utc(),
                 "seconds": time.monotonic()-started, "application_budget_bytes_so_far": bytes_accounted}
        if run_id:
            saved = workspace/"public"/"runs"/run_id
            for key in ("state.json", "resources.json", "events.json", "scenario.json", "inventory.json"):
                if (saved/key).exists():
                    event.setdefault("artifacts", []).append(key)
            if item["condition"] == "R":
                view = read_json(saved/"r1"/"routing.json", {})
                loaded = view.get("decisions", [])
                counts = Counter(row["policy"] for row in loaded)
                event["decisions"] = counts
                if state_name == "completed" and counts != {item["policy"]:4,"manual":6}:
                    event.update(state="invalid", reason="Registro de decisões incompleto.")
                    rows_failed += 1
        with index.open("a") as stream:
            stream.write(json.dumps(event, ensure_ascii=False)+"\n")
        print(utc(), "fim", {k:v for k,v in event.items() if k!="artifacts"}, flush=True)
        if bytes_accounted > protocol["thresholds"].get("max_campaign_gib",7)*1024**3:
            raise RuntimeError("Campanha abortada pelo teto de bytes observáveis.")
        if rows_failed >= protocol["thresholds"]["failures_before_stop"]:
            raise RuntimeError("Campanha abortada pelo teto de execuções falhas/inválidas.")


def command_output(*args):
    return subprocess.check_output(args, cwd=ROOT, text=True, timeout=16).strip()


def platform_machine():
    return {"architecture": platform.machine(), "kernel": platform.release(),
            "cpu": os_cpu_count(), "os": platform.freedesktop_os_release().get("PRETTY_NAME")}


def os_cpu_count():
    return len([line for line in Path("/proc/cpuinfo").read_text().splitlines() if line.startswith("processor")])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("pilot","freeze","main"))
    parser.add_argument("workspace", type=Path)
    parser.add_argument("output", type=Path)
    a = parser.parse_args()
    fixture = Runner(a.workspace).fixture
    if a.stage == "freeze":
        freeze(a.output, fixture)
    elif a.stage == "pilot":
        rows = [{"block": f"pilot-{i}", "clients": n, "rep": 1, "condition": c,
                 "scenario": plan(c, n, 1, "least-load" if c == "R" else None), "sequence": i}
                for i, (c,n) in enumerate((("A",1),("C",10),("D",10),("R",10)),1)]
        rows[-1]["policy"] = "least-load"
        run(a.workspace, a.output, {"thresholds": {"minimum_free_gib":3, "run_timeout_s":105,
                                                  "failures_before_stop":2}}, rows)
    else:
        protocol = read_json(a.output/"protocol.json")
        if protocol["code"] != source_hashes() or protocol["media_manifest_sha256"] != sha256(
            (fixture/"media-manifest.json").read_bytes()).hexdigest():
            raise RuntimeError("Arquivos mudaram após o congelamento.")
        run(a.workspace, a.output, protocol, protocol["matrix"])


if __name__ == "__main__":
    main()
