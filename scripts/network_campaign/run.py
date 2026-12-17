"""Matriz local 05.3 sobre o Experiment Runner. Um processo supervisiona um bloco."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import random
import shutil
import signal
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / part) for part in ("portal", "scripts", "scripts/benchmarks", "tests")]
from campaign import await_until, cancel, submit
from experiment_records import ndjson, utc
from lab.contract import read_json, scenario, write_json
from netem_runner import Pilots, profile

VERSION = "00000000000000000000000000000053"
SEED = 530641
TERMINAL = {"completed", "cancelled", "failed"}
POLICIES = ("round-robin", "least-latency", "adaptive")


def asset(media=1, quality="fixed"):
    return {"media_id": f"{media:032x}", "version": VERSION, "profile": quality}


def group(ident, count, dest, *, policy=None, offset=0, requests=5):
    spec = {"id": ident, "clients": count, "destination": dest, "assets": [asset()],
            "workload": "paced", "arrival": "simultaneous", "offset_s": offset,
            "duration_s": 21, "max_requests": requests, "prefetch_s": 4}
    if policy:
        spec["policy"] = policy
    return spec


def treatment(link, duration, *, at=0, direction="both", delay=0, jitter=0, rate=None, loss=0):
    return {**profile(link, at, duration, direction=direction, rate=rate, delay=delay),
            "jitter_ms": jitter, "loss_pct": loss,
            "distribution": "normal" if jitter else "uniform"}


def specification(name, condition, rep, groups, duration, plan=None, *, browser=False):
    clients = sum(row["clients"] for row in groups) or 1
    spec = {"schema_version": 2, "environment": "local", "condition": condition,
            "mode": "exploratory" if browser else "scientific", "browser": browser,
            "network_plan": plan or [],
            "load": {"schema_version": 1, "name": name, "seed": SEED + rep, "retries": 0,
                     "timeout_s": 8, "global_limits": {"clients": clients, "connections": clients,
                     "rps": 32, "mib": 32, "duration_s": duration}, "groups": groups}}
    return scenario(spec)[0]


def short(experiment, rep, level, condition, plan=None, *, clients=2, duration=17, requests=5, saturated=False):
    dest = "origin" if condition == "A" else "edge-01"
    name = f"053-{experiment.lower()}-{rep}-{condition.lower()}-{level}"
    viewers = group("viewers", clients, dest, requests=requests)
    if saturated:
        viewers.update(workload="saturation", duration_s=duration-3)
    spec = specification(name, condition, rep, [viewers], duration, plan)
    if saturated:
        spec["load"]["timeout_s"] = 13
    return {"experiment": experiment, "rep": rep, "level": level, "condition": condition,
            "clients": clients, "scenario": spec}


def matrix(cache_reps, factor_reps, browser_reps, route_reps, *, browser_static=False):
    rng = random.Random(SEED)
    rows = []
    for rep in range(1, cache_reps + 1):
        block = []
        for condition in "ABCD":
            link = "client-origin" if condition == "A" else "edge-01-origin"
            block.append(short("E01", rep, "base", condition, duration=16))
            block.append(short("E01", rep, "rtt50", condition, [treatment(link, 13, delay=25)], duration=16))
        if rep <= factor_reps:
            block.append(short("E01", rep, "access50", "D", [treatment("client-edge-01", 13, delay=25)], duration=16))
        rng.shuffle(block)
        rows.extend(block)
    for rep in range(1, browser_reps + 1):
        schedule = [treatment("client-edge-01", duration, at=offset, direction="reverse", rate=rate)
                    for offset, duration, rate in [(0, 27, 8), (27, 45, 1), (72, 41, 3), (113, 50, 8)]]
        if browser_static:
            schedule = [treatment("client-edge-01", 177, direction="reverse", rate=2)]
        for mode in rng.sample(["fixed", "auto"], 2):
            name = f"053-e05-{rep}-{mode}"
            rows.append({"experiment": "E05", "rep": rep, "level": mode, "condition": "C", "clients": 0,
                         "scenario": specification(name, "C", rep, [], 180, schedule, browser=True)})
    for rep in range(1, factor_reps + 1):
        block = [
            short("E02", rep, "delay40", "D", [treatment("client-edge-01", 13, delay=40)], duration=16),
            short("E02", rep, "jitter10", "D", [treatment("client-edge-01", 13, delay=40, jitter=10)], duration=16),
            short("E04", rep, "base", "D", duration=26, requests=9),
            short("E04", rep, "loss1", "D", [treatment("client-edge-01", 23, loss=1)], duration=26, requests=9),
        ]
        for clients in (1, 3):
            for rate in (2, 5):
                block.append(short("E03", rep, f"rate{rate}-c{clients}", "D",
                                   [treatment("client-edge-01", 34, direction="reverse", rate=rate)],
                                   clients=clients, duration=37, requests=3, saturated=True))
        rng.shuffle(block)
        rows.extend(block)
    for rep in range(1, route_reps + 1):
        target = "edge-01" if rep % 2 else "edge-02"
        for policy in rng.sample(POLICIES, len(POLICIES)):
            name = f"053-e06-{rep}-{policy}"
            plan = [treatment("client-" + target, 36, delay=45)]
            spec = specification(name, "R", rep, [group("directed", 1, target, offset=17),
                                  group("automatic", 4, "automatic", policy=policy, offset=17)], 40, plan)
            rows.append({"experiment": "E06", "rep": rep, "level": policy, "condition": "R",
                         "degraded": target, "clients": 5, "scenario": spec})
    return [{"sequence": i, **row} for i, row in enumerate(rows, 1)]


def source_hashes():
    names = ["scripts/network_campaign/run.py", "scripts/network_campaign/browser.py", "scripts/network_campaign/player.cjs",
             "scripts/experiment.py", "scripts/experiment_network.py", "scripts/netem/lab.py", "portal/lab/contract.py",
             "tests/experiment-browser.cjs", "generator/loadgen/routing.py", "edges/nginx.conf.template", "compose.experiment.yml"]
    return {name: sha256((ROOT/name).read_bytes()).hexdigest() for name in names}


def save_protocol(path, protocol):
    if path.exists():
        raise ValueError("Protocolo já existe.")
    write_json(path, protocol)
    path.with_suffix(".sha256").write_text(sha256(path.read_bytes()).hexdigest()+"  "+path.name+"\n")


def continuation(path, previous, directory, reason):
    source = read_json(previous)
    parent_hash = sha256(previous.read_bytes()).hexdigest()
    if previous.with_suffix(".sha256").read_text().split()[0] != parent_hash:
        raise ValueError("O protocolo pai diverge do checksum.")
    completed = list(ndjson(directory/"index.jsonl"))
    valid = {row["sequence"]: row for row in completed if row["valid"]}
    actual = read_json(directory/"budget.json")
    if not valid or not actual or not actual["elapsed_s"]:
        raise ValueError("O supervisor anterior não publicou o orçamento e o índice.")
    caps = dict(source["caps"])
    caps["elapsed_s"] = int(caps["elapsed_s"] - actual["elapsed_s"])
    caps["body_bytes"] -= actual["bytes_accounted"]
    if caps["elapsed_s"] <= 300 or caps["body_bytes"] <= 256*1024**2:
        raise ValueError("A reserva global não comporta outra execução.")
    hashes = source_hashes()
    replaced = {key for key, value in source["source"].items() if hashes.get(key) != value}
    permitted = {"scripts/netem/lab.py", "scripts/network_campaign/run.py"}
    if not replaced <= permitted:
        raise ValueError("Mudança no tratamento ou na instrumentação da campanha congelada.")
    rows = [row for row in source["matrix"] if row["sequence"] not in valid]
    prior = [{"experiment": row["experiment"], "rep": row["rep"], "clients": row["clients"],
              "demand_key": row["demand_key"]} for row in valid.values() if row.get("demand_key")]
    save_protocol(path, {**source, "frozen_utc": utc(), "parent_protocol_sha256": parent_hash,
                         "continuation_reason": reason,
                         "elapsed_previous_stage_s": actual["elapsed_s"], "previous_body_bytes": actual["bytes_accounted"],
                         "previous_valid": sorted(valid),
                         "previous_invalid_attempts": [row["sequence"] for row in completed if not row["valid"]],
                         "prior_demand": prior, "source": hashes, "matrix": rows, "caps": caps})


def freeze(path, fixture, counts, browser_static, elapsed_preparation, previous_body_bytes):
    if path.exists():
        raise ValueError("Protocolo já existe.")
    rows = matrix(*counts, browser_static=browser_static)
    fixed = next(row for row in read_json(fixture/"catalog.json") if row["id"] == f"{1:032x}")
    fixture_version = fixed["manifest_path"].split("/")[3]
    for row in rows:
        for group_spec in row["scenario"]["load"]["groups"]:
            for item in group_spec["assets"]:
                item["version"] = fixture_version
    predicted = 480 + sum(row["scenario"]["load"]["global_limits"]["duration_s"] + 45 for row in rows)
    if len(rows) > 90 or predicted > 6140:
        raise ValueError("Estimativa ultrapassa a reserva de execução.")
    manifest = fixture/"media-manifest.json"
    if manifest.is_file():
        for rel, item in read_json(manifest)["objects"].items():
            obj = fixture/"public"/rel
            if obj.stat().st_size != item["bytes"] or sha256(obj.read_bytes()).hexdigest() != item["sha256"]:
                raise ValueError("Objeto do corpus diverge de seu manifesto.")
    if not 0 <= elapsed_preparation < 6900 or not 0 <= previous_body_bytes < 8*1024**3 - 256*1024**2:
        raise ValueError("A reserva global não comporta outra execução.")
    protocol = {"frozen_utc": utc(), "seed": SEED, "matrix": rows, "predicted_seconds": predicted,
                "elapsed_preparation_s": elapsed_preparation, "previous_body_bytes": previous_body_bytes,
                "browser_treatment": "static-2-mbps" if browser_static else "timeline",
                "caps": {"runs": 90, "elapsed_s": 7200 - elapsed_preparation, "body_bytes": 8 * 1024**3 - previous_body_bytes, "browser_mib_per_run": 128,
                         "virtual_mib_per_run": 32, "warm_mib_per_run": 64,
                         "minimum_free_gib": 5, "minimum_ram_mib": 480, "consecutive_invalid": 2,
                         "maximum_scheduled_lag_s": 5, "minimum_cdp_join": .9},
                "catalog_sha256": sha256((fixture/"catalog.json").read_bytes()).hexdigest(),
                "media_manifest_sha256": sha256((fixture/"media-manifest.json").read_bytes()).hexdigest()
                    if (fixture/"media-manifest.json").is_file() else None,
                "source": source_hashes()}
    save_protocol(path, protocol)


def record(path, row):
    with path.open("a") as output:
        print(json.dumps(row, sort_keys=True), file=output)


def space_ok(pilots, thresholds):
    free = shutil.disk_usage(pilots.ws).free
    available = next(int(row.split()[1])*1024 for row in Path("/proc/meminfo").read_text().splitlines()
                     if row.startswith("MemAvailable:"))
    if free < thresholds["minimum_free_gib"]*1024**3 or available < thresholds["minimum_ram_mib"]*1024**2:
        raise RuntimeError("Limites de RAM ou disco atingidos.")


def execute(pilots, rows, caps, *, reuse=False, prior=()):
    path = pilots.evidence/"index.jsonl"
    if path.exists():
        raise ValueError("Use outro diretório de evidências para uma nova tentativa.")
    started = time.monotonic()
    invalid = total_bytes = 0
    active = None
    keys = {(row["experiment"], row["rep"], row["clients"]): row["demand_key"] for row in prior}
    try:
        pilots.start("campaign", *(("--no-build",) if reuse else ()))
        platform = await_until(lambda: read_json(pilots.ws/"public/platform.json", {}),
                               lambda row: row.get("online"), 15)
        if platform["upstream"] != "http://origin" or not platform["netem"]["available"]:
            raise RuntimeError("A topologia local não está pronta para a campanha.")
        write_json(pilots.evidence/"platform.json", platform)
        for item in rows:
            spec = item["scenario"]
            if time.monotonic()-started > caps["elapsed_s"]-300 or total_bytes > caps["body_bytes"]-256*1024**2:
                raise RuntimeError("Orçamento global atingido antes da próxima rodada.")
            space_ok(pilots, caps)
            info = {k: v for k, v in item.items() if k != "scenario"}
            t0 = time.monotonic()
            write_json(pilots.evidence/(spec["load"]["name"]+".scenario.json"), spec)
            await_until(lambda: read_json(pilots.ws/"public/platform.json"),
                        lambda row: row.get("online") and not row.get("active"), 15)
            active = submit(pilots.ws, spec)
            print(utc(), active, info, flush=True)
            record(pilots.evidence/"started.jsonl", {**info, "run_id": active, "utc": utc()})
            path_run = pilots.runpath(active)
            browser_note = None
            if spec["browser"]:
                from browser import play
                browser_note = play(active, item, pilots.evidence)
                if browser_note:
                    cancel(pilots.ws, active)
            expiry = spec["load"]["global_limits"]["duration_s"]+115
            view = await_until(lambda: read_json(path_run/"state.json", {}),
                               lambda row: row.get("state") in TERMINAL, expiry)
            if not (view["network_restored"] and view["cache_restored"]):
                raise RuntimeError("Restauração falhou. A campanha foi interrompida.")
            part = path_run/"r1"
            network = read_json(part/"network.json", {})
            stats = read_json(part/"summary.json", {}) or {}
            at = read_json(part/"attribution.json", {})
            logged_media = sum(row["body_bytes_sent"] for filename in ("origin.jsonl", "edges.jsonl")
                               for row in ndjson(part/filename))
            browser_body = 0
            browser_mib = None
            valid = view["state"] == "completed" and not browser_note and network.get("complete", False)
            reason = browser_note or view.get("reason")
            block = (item["experiment"], item["rep"], item["clients"])
            demand = at.get("demand_key")
            if valid and not spec["browser"] and (not demand or (item["sequence"] and not at.get("network_steady_for_demand"))):
                valid, reason = False, "Tratamento estático ou demanda integral não verificados."
            if spec["browser"] and valid:
                from browser import reconcile
                reconciled = reconcile(path_run, pilots.evidence/(active+".chrome.jsonl"))
                write_json(pilots.evidence/(active+".reconciled.json"), reconciled)
                browser_mib = reconciled["body_bytes"] / 1024**2
                if browser_mib > caps["browser_mib_per_run"]:
                    raise RuntimeError("Orçamento de tráfego do navegador excedido.")
                browser_body = reconciled["body_bytes"]
                valid = reconciled["valid"] and reconciled["coverage"] >= caps["minimum_cdp_join"]
                if not valid:
                    reason = "Cobertura insuficiente ou reprodução incompleta."
            elif valid and demand != keys.setdefault(block, demand):
                valid, reason = False, "Demanda divergiu dentro do bloco."
            if item["experiment"] == "E06" and valid:
                decisions = read_json(part/"routing.json", {})["decisions"]
                chosen = [row for row in decisions if row["policy"] == item["level"]]
                if len(chosen) != 4:
                    valid, reason = False, "Quatro decisões automáticas não foram confirmadas."
            if spec["browser"] and valid:
                lag = max((row["confirmed"]["monotonic_s"] - row["requested"]["monotonic_s"]
                           for row in network["applied"] if row["source"] == "scheduled"), default=0)
                if lag > caps["maximum_scheduled_lag_s"]:
                    valid, reason = False, "A transição ultrapassou a tolerância congelada."
            # Ambos os saltos contam no orçamento. O MiB adicional reserva
            # os pequenos corpos de catálogo, controle, prontidão e sondagem.
            wire = max(logged_media, stats.get("successful_bytes", 0), browser_body) + 1024**2
            total_bytes += wire
            invalid = 0 if valid else invalid+1
            record(path, {**info, "run_id": active, "state": view["state"], "valid": valid, "reason": reason,
                          "elapsed_s": time.monotonic()-t0, "total_s": time.monotonic()-started,
                          "bytes_accounted": wire, "browser_mib": browser_mib, "demand_key": demand,
                          "total_bytes": total_bytes})
            active = None
            if invalid >= caps["consecutive_invalid"]:
                raise RuntimeError("Duas rodadas consecutivas inválidas.")
    finally:
        try:
            if active:
                cancel(pilots.ws, active)
        finally:
            pilots.stop()
        write_json(pilots.evidence/"budget.json", {"elapsed_s": time.monotonic()-started,
                                                   "bytes_accounted": total_bytes})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=["freeze", "run", "pilot", "pilot-browser", "resume-freeze"])
    parser.add_argument("protocol", type=Path)
    parser.add_argument("fixture", type=Path)
    parser.add_argument("--workspace", type=Path)
    parser.add_argument("--evidence", type=Path)
    parser.add_argument("--counts", type=int, nargs=4, default=(5, 2, 3, 2))
    parser.add_argument("--browser-static", action="store_true")
    parser.add_argument("--elapsed-preparation", type=int, default=0)
    parser.add_argument("--previous-body-bytes", type=int, default=0)
    parser.add_argument("--only", nargs="+", choices=[f"E0{i}" for i in range(1, 7)])
    parser.add_argument("--reuse", action="store_true")
    parser.add_argument("--previous-protocol", type=Path)
    parser.add_argument("--reason", default="Retomada após interrupção do laboratório.")
    args = parser.parse_args()
    if args.operation == "resume-freeze":
        continuation(args.protocol, args.previous_protocol, args.evidence, args.reason)
        return
    if args.operation == "freeze":
        freeze(args.protocol, args.fixture, args.counts, args.browser_static,
               args.elapsed_preparation, args.previous_body_bytes)
        return
    protocol = read_json(args.protocol)
    actual = sha256(args.protocol.read_bytes()).hexdigest()
    if actual != args.protocol.with_suffix(".sha256").read_text().split()[0]:
        raise ValueError("Protocolo alterado depois do congelamento.")
    if any(sha256((ROOT/name).read_bytes()).hexdigest() != value for name, value in protocol["source"].items()):
        raise ValueError("Código diverge do congelamento.")
    if protocol["catalog_sha256"] != sha256((args.fixture/"catalog.json").read_bytes()).hexdigest():
        raise ValueError("Catálogo diverge do congelamento.")
    media = args.fixture/"media-manifest.json"
    if protocol["media_manifest_sha256"] and sha256(media.read_bytes()).hexdigest() != protocol["media_manifest_sha256"]:
        raise ValueError("Manifesto de corpus diverge do congelamento.")
    rows = [r for r in protocol["matrix"] if not args.only or r["experiment"] in args.only]
    if args.operation == "pilot":
        rows = [next(row for row in rows if row["condition"] == "C" and row["level"] == "rtt50")]
        if protocol["media_manifest_sha256"]:
            schedule = [treatment("client-edge-01", 7, at=offset, direction="reverse", rate=rate)
                        for offset, rate in [(0, 8), (7, 1), (14, 3), (21, 8)]]
            pilot = short("E03", 0, "pilot-transition", "C", schedule, clients=1, duration=38)
            rows.append({"sequence": 0, **pilot})
    if args.operation == "pilot-browser":
        rows = [next(row for row in rows if row["experiment"] == "E05" and row["level"] == "auto")]
    pilots = Pilots(args.workspace, args.fixture, args.evidence)
    args.evidence.mkdir(parents=True, exist_ok=True)
    if not (args.workspace/"workspace.json").exists():
        pilots.execute("init", args.workspace, "--fixture", args.fixture)
    def interrupt(*_):
        raise KeyboardInterrupt
    for mark in (signal.SIGINT, signal.SIGTERM):
        signal.signal(mark, interrupt)
    try:
        execute(pilots, rows, protocol["caps"], reuse=args.reuse, prior=protocol.get("prior_demand", ()))
    except KeyboardInterrupt:
        raise SystemExit(130)


if __name__ == "__main__":
    main()
