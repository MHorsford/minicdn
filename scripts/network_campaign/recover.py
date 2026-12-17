"""Reconstrói a atribuição HTTP de um volume sobrevivente de uma rodada."""
import argparse
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
from statistics import median


def rows(path):
    if path.is_file():
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.startswith("{"):
                try:
                    yield json.loads(line)
                except ValueError:
                    continue


def media_logs(project, manifest, output):
    lookup = defaultdict(list)
    upstream = defaultdict(list)
    for service in ("origin", "edge1", "edge2"):
        with (output/(service+".jsonl")).open("w", encoding="utf-8") as file:
            for event in rows(project/(service+".log")):
                uri = event.get("uri", "").lstrip("/")
                if uri not in manifest or not event.get("request_id"):
                    continue
                event.pop("remote_addr", None)
                serialized = json.dumps(event, ensure_ascii=False)
                print(serialized, file=file)
                lookup[event["request_id"]].append(event)
                if service == "origin" and event.get("via_edge_request_id"):
                    upstream[event["via_edge_request_id"]].append(event)
    return lookup, upstream


def recover(root, corpus, destination):
    manifest = json.loads(corpus.read_text())["objects"]
    destination.mkdir(parents=True, exist_ok=True)
    archive = []
    for project in sorted(root.iterdir()):
        if not (project/"generator").is_dir():
            continue
        out = destination/project.name
        out.mkdir(exist_ok=True)
        lookup, upstream = media_logs(project, manifest, out)
        declared = []
        for spec in sorted((project/"generator").glob("*/manifest.json")):
            meta = json.loads(spec.read_text())
            demand = [r for r in rows(spec.with_name("requests.jsonl")) if r.get("phase") == "demand"]
            is_plan = spec.parent.name.endswith("-plan")
            declared.append({"run_id": spec.parent.name, "name": meta["scenario"]["name"], "planning": is_plan})
            if is_plan:
                continue
            requested = [r for r in demand if r.get("requested")]
            successes = [r for r in requested if r["status"] == 200 and not r.get("error")]
            same = [r for r in successes if manifest.get(r["path"].lstrip("/"), {}).get("sha256") == r["sha256"]]
            matched = [r for r in successes if any(
                e["uri"] == r["path"] and str(e["status"]) == str(r["status"]) and e["body_bytes_sent"] == r["bytes"]
                for e in lookup[r["request_id"]])]
            cache = Counter(r.get("cache_status") or "ORIGIN" for r in matched)
            forwarded = [event for r in matched for event in upstream[r["request_id"]]]
            archive.append({"project": project.name, "run_id": spec.parent.name, "scenario": meta["scenario"]["name"],
                            "requests": len(requested), "successes": len(successes), "sha256_matching_regenerated": len(same),
                            "matched_server_logs": len(matched), "edge_and_origin_states": dict(cache),
                            "origin_forwarded_logged_bytes": sum(e["body_bytes_sent"] for e in forwarded),
                            "median_total_ms": median(r["total_ms"] for r in successes) if successes else None,
                            "scope": "HTTP restaurado. Cronologia de filas e validade do Runner indisponíveis."})
        (out/"index.json").write_text(json.dumps(declared, indent=2, ensure_ascii=False)+"\n", encoding="utf-8")
    (destination/"salvaged.json").write_text(json.dumps(archive, indent=2, ensure_ascii=False)+"\n", encoding="utf-8")
    if archive:
        with (destination/"salvaged.csv").open("w", encoding="utf-8", newline="") as out:
            writer = csv.DictWriter(out, fieldnames=list(archive[0]))
            writer.writeheader()
            writer.writerows(archive)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("docker_archive", "media_manifest", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    recover(args.docker_archive, args.media_manifest, args.output)
