#!/usr/bin/env python3
"""Exporta todos os registros G terminados, sem enviar tráfego ao Origin."""
import json, os, time, tarfile
from pathlib import Path
WORK=Path(os.environ.get('MINICDN_WORKSPACE',str(Path.home()/'.local/state/minicdn/platform-wan')))
PUBLIC=WORK/'public'/'runs'
def read(p):return json.loads(p.read_text())
rows=[]
for folder in sorted(PUBLIC.glob('*')):
    try:
        spec=read(folder/'scenario.json');state=read(folder/'state.json')
    except (OSError,ValueError):continue
    if spec.get('w2')!='G' or state.get('state') not in ('completed','failed','cancelled'):continue
    rows.append((folder,state))
if not rows:raise SystemExit('Nenhuma rodada G terminada encontrada. Não repita automaticamente.')
output=Path.home()/f'abr_resultados-{time.time_ns()}.tar.gz'
with tarfile.open(output,'x:gz') as tar:
    for folder,state in rows:
        print(folder.name,state.get('state'),state.get('reason'))
        tar.add(folder,arcname='runs/'+folder.name)
    manifest=WORK/'abr-dynamic-backup'/'manifest.json'
    if manifest.exists():tar.add(manifest,arcname='patch-manifest.json')
print('Arquivo:',output)
