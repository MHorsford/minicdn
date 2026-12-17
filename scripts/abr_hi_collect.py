#!/usr/bin/env python3
"""Exporta todas as tentativas H/I e preparações 120 s, sem executar rodadas."""
import argparse,json,os,tarfile,time
from pathlib import Path
ROOT=Path(os.environ.get('MINICDN_WORKSPACE',str(Path.home()/'.local/state/minicdn/platform-wan')))
PROJECT=Path(__file__).resolve().parents[1]
a=argparse.ArgumentParser(description=__doc__);a.add_argument('--workspace',type=Path,default=ROOT);args=a.parse_args()
def read(p):
    try:return json.loads(p.read_text())
    except (OSError,ValueError):return {}
rows=[]
for f in sorted((args.workspace/'public/runs').glob('*')):
    if not f.is_dir():continue
    spec=read(f/'scenario.json');state=read(f/'state.json');w2=read(f/'r1/w2.json')
    kind=spec.get('w2') or w2.get('condition');name=spec.get('load',{}).get('name')
    match=kind in ('H','I') or name in ('abr-dynamic-h','abr-dynamic-i') or (kind=='prepare' and spec.get('browser_plan',{}).get('play_seconds')==120)
    if match and state.get('state') in ('completed','failed','cancelled'):rows.append((f,state,kind))
if not rows:raise SystemExit('Nenhuma tentativa H/I ou preparação 120 s terminal encontrada. Não repita automaticamente.')
out=Path.home()/f'abr_hi_resultados-{time.time_ns()}.tar.gz'
with tarfile.open(out,'x:gz') as tar:
    for f,state,kind in rows:
        print(f.name,kind,state.get('state'),state.get('reason'));tar.add(f,arcname='runs/'+f.name)
    for p in [PROJECT/'abr_hi_payload/manifest.json',PROJECT/'abr_hi_payload/changes.diff']:
        if p.exists():tar.add(p,arcname='installation/'+p.name)
print('Arquivo:',out)
