#!/usr/bin/env python3
"""Piloto local de startup. Nunca abre janela WAN; utiliza HTTPS normal.
Não executar juntamente com o Runner em demanda, clientes rápidos ou portal normal.
"""
import argparse
import json
import os
from pathlib import Path
import re
import secrets
import time
import urllib.request

from experiment import Runner
from experiment_docker import PORTS, http_get

ROOT=Path(os.environ.get('MINICDN_WORKSPACE',Path.home()/'.local/state/minicdn/platform-wan'))
CONTROL=ROOT/'startup-pilot-control.json'
CORPUS=Path(__file__).resolve().parents[1]/'portal/static/startup-pilot-corpus.json'
ORDER='ABCD'

def save(path,obj):
    tmp=path.with_suffix('.tmp')
    tmp.write_text(json.dumps(obj,indent=2,ensure_ascii=False)+'\n')
    tmp.replace(path)

def read(path): return json.loads(path.read_text())

def idle():
    state=read(ROOT/'public/platform.json')
    if not state.get('online') or state.get('active') or state.get('wan',{}).get('open') or state.get('wan',{}).get('sealed'):
        raise RuntimeError('Plataforma deve estar online, ociosa e com WAN experimental fechada.')
    quick=state.get('quick') or {}
    if (quick.get('network') or {}).get('profile') or ((quick.get('clients') or {}).get('groups') or {}):
        raise RuntimeError('Encerre clientes rápidos e restaure o perfil de rede antes do piloto.')
    if (ROOT/'wan/w2-cache-policy.txt').exists():
        raise RuntimeError('Política temporária de TTL W2 ainda presente; conferir antes do piloto.')
    r=Runner(ROOT)
    inventory=r.docker.verify()
    if inventory.get('edge_path')!='https-direct':
        raise RuntimeError('O perfil não é HTTPS direto.')
    return r,inventory

def zones():
    return {e:http_get(PORTS[e], '/_diag/cache', limit=128)[2].decode().strip() for e in ('edge-01','edge-02')}

def normal(r):
    if set(zones().values())!={'hls'}:
        r.apply_cache('hls')
    if set(zones().values())!={'hls'}: raise RuntimeError('Não foi possível restaurar a zona normal.')

def page_check():
    for name in ('startup-pilot.html','startup-pilot.mjs','startup-pilot-corpus.json'):
        with urllib.request.urlopen('http://127.0.0.1:8090/static/'+name,timeout=4) as response:
            if response.status!=200: raise RuntimeError('Página do piloto indisponível')
            if name.endswith('.json') and json.load(response)!=read(CORPUS): raise RuntimeError('Corpus do contêiner divergente')
            if name.endswith('.mjs') and response.read()!=CORPUS.with_name(name).read_bytes(): raise RuntimeError('JavaScript servido diverge do arquivo local; reconstrua o portal.')

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest='cmd',required=True)
    sub.add_parser('preflight')
    init=sub.add_parser('init');init.add_argument('--authorize-pilot',action='store_true',required=True)
    case=sub.add_parser('case');case.add_argument('condition',choices=list(ORDER))
    record=sub.add_parser('record');record.add_argument('file',type=Path)
    sub.add_parser('restore')
    sub.add_parser('retry-a', help='Autoriza uma única repetição de A, debitando a tentativa anterior.')
    args=parser.parse_args()
    r,inventory=idle()
    if args.cmd=='preflight':
        print('Perfil:',inventory['edge_path'],'| zonas:',zones())
        c=read(CORPUS);print('Corpus:',len(c['objects']),'objetos;',sum(x['bytes'] for x in c['objects']),'bytes')
        page_check(); print('Página local disponível. Nenhuma consulta de mídia foi feita.');return
    if args.cmd=='init':
        if CONTROL.exists(): raise RuntimeError('Já há um piloto registrado. Não reinicie nem substitua seus registros.')
        if set(zones().values())!={'hls'}: raise RuntimeError('Caches fora da zona normal; conferir antes de autorizar.')
        page_check();pid=secrets.token_hex(12)
        d=ROOT/'startup-pilots'/pid;d.mkdir(parents=True,exist_ok=False)
        save(d/'inventory.json',inventory);save(d/'corpus.json',read(CORPUS))
        s={'pilot':pid,'next':0,'pending':None,'status':'ready','authorized_attempts':64,'authorized_reserved_bytes':40*1048576}
        save(CONTROL,s);print('Piloto autorizado:',pid);return
    s=read(CONTROL);d=ROOT/'startup-pilots'/s['pilot']
    if args.cmd=='restore':
        normal(r);s['status']='stopped';s['pending']=None;save(CONTROL,s);print('Zona normal restaurada. Evidências preservadas em',d);return
    if args.cmd=='retry-a':
        page_check()
        if s['status']!='review' or s['next']!=0 or s.get('pending') or s.get('retry_a') or not (d/'A.json').is_file():
            raise RuntimeError('Repetição não autorizada: exige A original em revisão e sem repetição prévia.')
        old=read(d/'A.json'); ledger=old['ledger']
        if old.get('pilot')!=s['pilot'] or old.get('condition')!='A' or old.get('eligible') is not False or ledger.get('cases')!={'A':'review'}:
            raise RuntimeError('Registro original incompatível.')
        if set(zones().values())!={'hls'}: raise RuntimeError('Restaure a zona normal antes de repetir.')
        if ledger['attempts']>=s['authorized_attempts'] or ledger['reserved_bytes']>=s['authorized_reserved_bytes']: raise RuntimeError('Orçamento esgotado.')
        s['retry_a']={'attempts':ledger['attempts'],'reserved_bytes':ledger['reserved_bytes']};s['status']='ready';save(CONTROL,s)
        print('Repetição única autorizada; orçamento anterior preservado:',ledger);return
    if args.cmd=='case':
        page_check()
        if s['status']!='ready' or s['pending'] or s['next']>=len(ORDER) or ORDER[s['next']]!=args.condition:
            raise RuntimeError('Condição fora da sequência ou piloto pendente de auditoria.')
        c=args.condition
        if set(zones().values())!={'hls'}: raise RuntimeError('Zona anterior não restaurada.')
        zone='hls' if c=='A' else 'off' if c=='B' else 'lab_'+secrets.token_hex(12)+'_1'
        s['pending']={'condition':c,'zone':zone,'started_epoch':time.time()};save(CONTROL,s)
        try:
            if zone!='hls': r.apply_cache(zone)
            if set(zones().values())!={zone}: raise RuntimeError('Zona efetiva divergente')
            save(d/(c+'-cache.json'),{'zone':zone,'observed':zones()})
        except Exception:
            normal(r);s['status']='stopped';s['pending']=None;save(CONTROL,s);raise
        print('Abra somente esta página no mesmo navegador/perfil:')
        retry=s.get('retry_a') if c=='A' else None
        suffix=('&retry=1&base_attempts='+str(retry['attempts'])+'&base_reserved='+str(retry['reserved_bytes'])) if retry else ''
        print('http://127.0.0.1:8090/static/startup-pilot.html?pilot='+s['pilot']+'&case='+c+'&zone='+zone+suffix)
        print('Clique Iniciar, exporte o JSON e feche a página antes de registrar.')
        return
    if args.cmd=='record':
        p=s.get('pending')
        if not p: raise RuntimeError('Não há condição pendente.')
        obj=read(args.file)
        if (obj.get('pilot'),obj.get('condition'),obj.get('zone'))!=(s['pilot'],p['condition'],p['zone']):
            raise RuntimeError('Registro não pertence à condição ativa.')
        c=p['condition']; retry=bool(s.get('retry_a') and c=='A'); target=d/('A-retry.json' if retry else c+'.json')
        if obj.get('protocol_revision')!=2 or bool(obj.get('retry_a'))!=retry: raise RuntimeError('Registro incompatível com a revisão do piloto.')
        if target.exists(): raise RuntimeError('Registro já preservado.')
        save(target,obj)
        corpus=read(CORPUS); rows={x['path']:x for x in corpus['objects']}; ledger=obj.get('ledger',{}); admissions=obj.get('admissions',[])
        old_attempts=0;old_reserved=0
        if retry:
            old_attempts=s['retry_a']['attempts'];old_reserved=s['retry_a']['reserved_bytes']
        elif s['next']:
            prior=ORDER[s['next']-1];old=read(d/('A-retry.json' if prior=='A' and s.get('retry_a') else prior+'.json'))['ledger'];old_attempts=old['attempts'];old_reserved=old['reserved_bytes']
        metrics=obj.get('metrics',{})
        good=(obj.get('eligible') is True and isinstance(metrics.get('position_advance_s'),(int,float)) and metrics['position_advance_s']>=corpus['play_seconds'] and obj.get('media_id')==corpus['media_id'] and obj.get('version')==corpus['version'] and obj.get('source_id')==('origin' if c=='A' else 'edge-02') and
              ledger.get('attempts')==old_attempts+len(admissions) and ledger.get('reserved_bytes')==old_reserved+sum(x['reserved_bytes'] for x in admissions) and
              ledger['attempts']<=64 and ledger['reserved_bytes']<=40*1048576 and all(x['path'] in rows and x['reserved_bytes']==rows[x['path']]['bytes']+65536 for x in admissions) and
              all(x.get('sha256')==rows[x['path']]['sha256'] and x['bytes']==rows[x['path']]['bytes'] for x in admissions if x.get('status')==200 and not x.get('error')) and
              len([x for x in admissions if x['phase']=='demand'])<=12 and (c!='D' or len([x for x in admissions if x['phase']=='warm'])==len(rows)))
        normal(r);s['pending']=None;s['next']+=1 if good else 0;s['status']='ready' if good and s['next']<4 else 'complete' if good else 'review';save(CONTROL,s)
        print('Elegibilidade preliminar:',good,'| zona normal restaurada | registro:',target)
        print('Métricas:',obj.get('metrics'),'| ledger:',ledger)
        if not good: print('Pare a coleta e envie este registro para revisão; não repita automaticamente.')

if __name__=='__main__':
    try: main()
    except Exception as e: raise SystemExit('ERRO: '+str(e))
