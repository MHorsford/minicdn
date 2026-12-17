#!/usr/bin/env python3
"""Export G attempts, including failed/cancelled. Can explicitly select a run ID."""
import argparse,json,os,re,tarfile,time
from pathlib import Path
ROOT=Path(os.environ.get('MINICDN_WORKSPACE',str(Path.home()/'.local/state/minicdn/platform-wan')))
P=ROOT/'public'/'runs'
a=argparse.ArgumentParser(description=__doc__);a.add_argument('--run');args=a.parse_args()
if args.run and not re.fullmatch(r'[a-f0-9]{24}',args.run):raise SystemExit('ID inválido')
def read(f):
    try:return json.loads(f.read_text())
    except (OSError,ValueError):return {}
folders=[P/args.run] if args.run else sorted(P.glob('*'))
rows=[]
for f in folders:
    spec=read(f/'scenario.json');state=read(f/'state.json');w2=read(f/'r1'/'w2.json')
    name=spec.get('load',{}).get('name') or state.get('name')
    match=spec.get('w2')=='G' or w2.get('condition')=='G' or name in ('abr-dynamic-g','abr-dynamic-g2')
    if state.get('state') not in ('completed','failed','cancelled'):
        if args.run:raise SystemExit(f'Rodada {f.name} inexistente ou não terminal: {state.get("state")}.')
        continue
    if match or args.run:rows.append((f,state))
if not rows:raise SystemExit('Nenhuma rodada G terminal encontrada. Use --run ID da execução.')
out=Path.home()/f'abr_resultados-{time.time_ns()}.tar.gz'
with tarfile.open(out,'x:gz') as tar:
    for f,state in rows:
        print(f.name,state.get('state'),state.get('reason'))
        tar.add(f,arcname='runs/'+f.name)
    for name in ('abr-dynamic-backup','abr-dynamic-v2-backup'):
        f=ROOT/name/'manifest.json'
        if f.exists():tar.add(f,arcname=name+'/manifest.json')
print('Arquivo:',out)
