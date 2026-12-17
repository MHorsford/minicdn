"""Empacota evidências JSON/JSONL sanitizadas, por run_id, com SHA-256."""
from hashlib import file_digest
import gzip
import json
from pathlib import Path
import sys

BLOCKED = (b"authorization:", b"private key-----", b"\\Users\\")

def checked(raw):
    if any(token.lower() in raw.lower() for token in BLOCKED):
        raise ValueError("Dado potencialmente privado no artefato.")
    return raw


def archive(root, out):
    out.mkdir()
    for name, path in (
        ("protocol.json",root/"main/protocol.json"), ("protocol.sha256",root/"main/protocol.sha256"),
        ("media-manifest.json",root/"fixture/media-manifest.json"), ("environment.json",root/"main/environment.json"),
        ("main.jsonl",root/"main/index.jsonl"), ("pilot.jsonl",root/"pilot/index.jsonl"),
        ("preparation-retry.jsonl",root/"preparation-retry/index.jsonl")):
        if path.exists():
            (out/name).write_bytes(checked(path.read_bytes()))
    for stage in ("pilot","main","qoe"):
        path=root/f"{stage}-lifecycle.txt"
        if path.exists():
            rows=[line.replace(str(root),"<workspace>") for line in path.read_text().splitlines()
                  if not line.startswith("#")]
            (out/f"{stage}-lifecycle.txt").write_bytes(checked(("\n".join(rows)+"\n").encode()))
    for name in ("retry-lifecycle.txt","qoe-initial-lifecycle.txt","regression-run.txt","final-inventory-wsl.txt","final-inventory-windows.txt",
                 "analysis-tools.txt","pdf-reading.txt"):
        path=root/name
        if path.is_file():
            (out/name).write_bytes(checked(path.read_text().replace(str(root),"<workspace>").encode()))
    for name in ("status","F01_01_1","F02_compose","F04_2","F04_portal","F03_TLS_join","initial-ativos","final-ativos"):
        path=root/"regression"/(name+".txt")
        if path.is_file():
            evidence_dir=out/"regression"
            evidence_dir.mkdir(exist_ok=True)
            (evidence_dir/path.name).write_bytes(checked(path.read_text().replace(str(root),"<workspace>").encode()))
    prior = root/"pilot-invalid-scenario/index.jsonl"
    if prior.exists():
        (out/"pilot-invalid-scenario.jsonl").write_bytes(checked(prior.read_bytes()))
    for n in (1,2):
        prior = root/f"pilot-start-attempt{n}.txt"
        if prior.exists():
            failures = [line.replace(str(root),"<workspace>") for line in prior.read_text().splitlines()
                        if not line.startswith("#")]
            (out/f"pilot-start-attempt{n}.txt").write_bytes(checked(("\n".join(failures)+"\n").encode()))
    by_zone={}
    storage=root/"cache-storage.json"
    if storage.is_file():
        by_zone=json.loads(storage.read_bytes())
        (out/storage.name).write_bytes(checked(storage.read_bytes()))
    runs = out/"raw"
    runs.mkdir()
    for index in ("pilot","main","pilot-invalid-scenario","preparation-retry"):
        file = out/(index+".jsonl")
        if not file.exists():
            continue
        for row in map(json.loads,file.read_text().splitlines()):
            run_id=row.get("run_id")
            if not run_id:
                continue
            source = root/"lab"/"public"/"runs"/run_id
            artifact = {}
            for key in ("state", "events", "scenario", "resources", "inventory"):
                path = source/(key+".json")
                if path.exists():
                    artifact[key] = json.loads(path.read_bytes())
            part = source/"r1"
            artifact["round"]={}
            for key in ("attribution","baseline","cache","clients","corpus","events","manifest","resources","routing","summary",
                        "trace","warm","planning/manifest"):
                path=part/(key+".json")
                if path.exists():
                    artifact["round"][key]=json.loads(path.read_bytes())
            for key in ("edges","origin","requests","planning/requests"):
                path=part/(key+".jsonl")
                if path.exists():
                    artifact["round"][key]=[json.loads(line) for line in path.read_text().splitlines()]
            artifact["cache_storage"] = {}
            for edge in ("edge-01","edge-02"):
                zone = artifact["round"].get("cache",{}).get("effective",{}).get(edge,"")
                if zone.startswith("lab_"):
                    artifact["cache_storage"][edge]=by_zone.get(edge,{}).get(
                        zone, {"bytes":None,"objects":None,"scope":"unavailable"})
            (runs/(run_id+".json.gz")).write_bytes(gzip.compress(checked(json.dumps(
                artifact, ensure_ascii=False).encode()), compresslevel=9, mtime=0))
    qoe = out/"qoe"
    qoe.mkdir()
    attempts = [(path,"") for path in sorted((root/"qoe").glob("*-*"))]
    attempts += [(path,"repair-") for path in sorted((root/"qoe-repair").glob("*-*"))]
    revision=root/"qoe-repair/revision.json"
    if revision.is_file():
        (out/"qoe-revision.json").write_bytes(checked(revision.read_bytes()))
        for file in ("qoe-before.py","player-before.cjs"):
            if (root/file).is_file():
                (out/(file+".txt")).write_bytes(checked((root/file).read_bytes()))
    for run,prefix in attempts:
        evidence={}
        for name in ("plan","exit","config","browser","warm"):
            file=run/(name+".json")
            if file.exists() and file.stat().st_size:
                evidence[name]=json.loads(file.read_bytes())
        for name in ("origin","edges"):
            file=run/(name+".jsonl")
            if file.exists():
                evidence[name]=[json.loads(line) for line in file.read_text().splitlines()]
        errors=run/"browser.stderr"
        if errors.exists() and errors.stat().st_size:
            evidence["errors"]=[line for line in errors.read_text().splitlines()
                                if "Users" not in line and "/home/" not in line and " at " not in line][:10]
        (qoe/(prefix+run.name+".json.gz")).write_bytes(gzip.compress(checked(json.dumps(evidence, ensure_ascii=False).encode()),
                                                            compresslevel=9, mtime=0))
    manifest = {}
    for path in sorted(out.rglob("*")):
        if path.is_file():
            with path.open("rb") as artifact:
                manifest[str(path.relative_to(out))] = file_digest(artifact,"sha256").hexdigest()
    (out/"SHA256SUMS").write_text("".join(f"{digest}  {name}\n" for name,digest in manifest.items()))


if __name__=="__main__":
    archive(*(Path(arg) for arg in sys.argv[1:]))
