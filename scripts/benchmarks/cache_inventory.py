"""Mede arquivos das zonas preservadas do laboratório, por montagem somente leitura."""
import json
import os
from pathlib import Path
import re

ZONE = re.compile(r"lab_[a-z0-9_]+")
ROOTS = (("edge-01", Path("/e1")), ("edge-02", Path("/e2")))


def inspect(zone):
    errors = []
    count = total = 0
    for directory, _, names in os.walk(zone, onerror=lambda error: errors.append(error)):
        for name in names:
            file = Path(directory)/name
            st = file.lstat()
            if file.is_file() and not file.is_symlink():
                count += 1
                total += st.st_size
    if errors:
        return {"objects":None,"bytes":None,"scope":"unavailable"}
    return {"objects":count,"bytes":total,"scope":"post-run-read-only"}


data = {}
for edge, parent in ROOTS:
    data[edge] = {item.name:inspect(item) for item in sorted(parent.iterdir())
                  if ZONE.fullmatch(item.name) and item.is_dir() and not item.is_symlink()}
print(json.dumps(data,sort_keys=True))
