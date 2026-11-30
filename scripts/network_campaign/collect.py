"""Publica somente metadados, telemetria e métricas locais da 05.3."""
import argparse
from hashlib import sha256
from pathlib import Path
import re
import shutil


EXTENSIONS = {".json", ".jsonl", ".txt", ".csv", ".svg", ".pdf", ".png", ".sha256"}
PRIVATE = re.compile(r"BEGIN (?:OPENSSH|RSA|EC) PRIVATE KEY|marcoshorsford\.tech|179\.236\.86\.228",
                     re.IGNORECASE)
WINDOWS_PROFILE = re.compile(r"(?:[a-zA-Z]:[\\/]+|/mnt/c/)Users[\\/]+[^\\/ \"']+", re.IGNORECASE)


def copy(src, output, labels):
    if src.is_symlink() or src.suffix not in EXTENSIONS or not src.is_file():
        return
    output.parent.mkdir(parents=True, exist_ok=True)
    if src.suffix in {".png", ".pdf"}:
        shutil.copyfile(src, output)
        return
    raw = src.read_text(encoding="utf-8", errors="replace")
    for value, marker in labels:
        raw = raw.replace(value, marker)
    raw = WINDOWS_PROFILE.sub("<perfil-windows>", raw)
    if PRIVATE.search(raw):
        raise ValueError(f"Dado de infraestrutura privada em {src.name}")
    sanitized = "\n".join(line.rstrip() for line in raw.splitlines()).rstrip("\n")
    output.write_text(sanitized + "\n" if sanitized else "", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    root, target = args.root.resolve(), args.destination.resolve()
    repo = Path(__file__).resolve().parents[2]
    labels = ((str(root), "<workspace-053>"), (str(repo), "<repositorio>"),
              (str(Path.home()), "<home>"))
    target.mkdir(parents=True, exist_ok=True)
    for name in ("pre", "campaign", "campaign-continued", "analysis", "salvaged", "startup-failed"):
        source = root/name
        for item in sorted(source.rglob("*")):
            copy(item, target/name/item.relative_to(source), labels)
    for label, folder in (("lab", root/"lab"), ("continuacao", root/"lab-restart"), ("pilot-abortado", root/"pilot")):
        source = folder/"public/runs"
        for item in sorted(source.rglob("*")):
            copy(item, target/"runs"/label/item.relative_to(source), labels)
        for item in (folder/"netem/events.jsonl", folder/"public/platform.json", folder/"workspace.json"):
            copy(item, target/"workspace"/label/item.name, labels)
    recovered = root/"docker"
    for project in sorted(recovered.glob("*")):
        allowed = (project/"lifecycle.txt", *(project/"generator").rglob("*"))
        for item in allowed:
            copy(item, target/"docker-surviving"/item.relative_to(recovered), labels)
    for name in ("protocol.json", "protocol.sha256", "continued.json", "continued.sha256", "inventory-final.txt", "regression.txt", "regression-unc-first.txt", "regression-readonly-first.txt",
                 "controller-regression.txt", "inventory-return.txt", "budget-final.json", "fixture-build.txt", "fixture-exit.txt"):
        copy(root/name, target/name, labels)
    copy(root/"corpus/media-manifest.json", target/"media-manifest.json", labels)
    records = []
    for path in sorted(target.rglob("*")):
        if path.is_file() and path.name != "SHA256SUMS":
            records.append(f"{sha256(path.read_bytes()).hexdigest()}  {path.relative_to(target)}")
    (target/"SHA256SUMS").write_text("\n".join(records)+"\n", encoding="utf-8")


if __name__=="__main__":
    main()
