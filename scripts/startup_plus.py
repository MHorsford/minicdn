#!/usr/bin/env python3
"""Seis blocos adicionais de startup. Não repete automaticamente tentativas."""
import json, math, os, secrets, subprocess, time, urllib.request, tarfile, fcntl, hashlib
from pathlib import Path
from urllib.parse import urlencode
from startup_pilot import ROOT, idle, normal, zones, read, save

CORPUS=Path(__file__).resolve().parents[1]/'portal/static/startup-plus-corpus.json'
STATE=ROOT/'startup-plus-state.json'
ORDER=[(b,c) for b,order in [(3,'BACD'),(4,'DCAB'),(5,'ABCD'),(6,'BCDA'),(7,'CDAB'),(8,'DABC')] for c in order]
LIMIT_ATTEMPTS=120
LIMIT_BYTES=75*1048576

def served():
    for name in ('startup-plus.html','startup-plus.mjs','startup-plus-corpus.json','network.mjs'):
        with urllib.request.urlopen('http://127.0.0.1:8090/static/'+name,timeout=5) as f:
            if f.read()!=CORPUS.with_name(name).read_bytes():
                raise RuntimeError('Arquivo servido divergente: '+name+'; reconstrua o portal.')

def downloads(name):
    roots=[Path.cwd(),Path.home()/'Downloads',*Path('/mnt/c/Users').glob('*/Downloads')]
    for root in roots:
        for p in root.glob(name+'*.json'):
            try:
                obj=read(p)
                if isinstance(obj,dict):yield p,obj
            except (OSError,ValueError):pass

def launch(url):
    print('\nAbra a página se não abrir automaticamente:\n'+url,flush=True)
    try:subprocess.run(['powershell.exe','-NoProfile','-Command',"Start-Process '"+url+"'"],timeout=15,check=True)
    except (OSError,subprocess.SubprocessError):pass

def valid(obj, state, trial, c, zone, rows, corpus):
    ledger=obj.get('ledger',{});ad=obj.get('admissions',[]);m=obj.get('metrics',{})
    assert (obj.get('pilot'),obj.get('trial'),obj.get('condition'),obj.get('zone'),obj.get('protocol_revision'))==(state['pilot'],trial,c,zone,3), 'Identidade divergente'
    assert ledger['attempts']==state['attempts']+len(ad)<=LIMIT_ATTEMPTS, 'Tentativas divergentes'
    assert ledger['reserved_bytes']==state['reserved_bytes']+sum(x['reserved_bytes'] for x in ad)<=LIMIT_BYTES, 'Reserva divergente'
    assert all(x['path'] in rows and x['reserved_bytes']==rows[x['path']]['bytes']+65536 for x in ad), 'Corpus divergente'
    assert obj.get('media_id')==corpus['media_id'] and obj.get('version')==corpus['version'] and obj.get('source_id')==('origin' if c=='A' else 'edge-02'), 'Fonte ou publicação divergente'
    assert sum(x['phase']=='demand' for x in ad)<=4, 'Limite de demanda excedido'
    if obj.get('eligible') is not True:return False,ledger
    assert obj['first_frame_dimensions']==[1280,640] and all(isinstance(m.get(k),(int,float)) and math.isfinite(m[k]) and 0<=m[k]<=30000 for k in ('startup_ms','first_frame_ms')), 'Métricas inválidas'
    assert all(not x.get('error') or (x['phase']=='demand' and 'AbortError' in x['error']) for x in ad), 'Erro HTTP ou de integridade'
    completed=[x for x in ad if not x.get('error')]
    assert all(x.get('status')==200 and x.get('bytes')==rows[x['path']]['bytes'] and x.get('sha256')==rows[x['path']]['sha256'] for x in completed),'Integridade não confirmada'
    warm=[x for x in completed if x['phase']=='warm']; demand=[x for x in completed if x['phase']=='demand']
    assert (set(x['path'] for x in warm)==set(rows) and len(warm)==len(rows) and all(x['cache']=='MISS' for x in warm)) if c=='D' else not warm, 'Aquecimento divergente'
    assert any(x['path']==corpus['playlist'] for x in demand) and any(x['path'].endswith('/segment00000.ts') for x in demand), 'Objetos de início ausentes'
    assert all(any(y['path']==x['path'] and y.get('transport')=='network' and y.get('bytes')==x['bytes'] and y.get('status')==200 for y in obj['requests']) for x in demand), 'Transferência não confirmada'
    expected={'A':None,'B':'DISABLED','C':'MISS','D':'HIT'}[c]
    assert all(x['cache']==expected for x in demand), 'Cache divergente'
    return True,ledger

def main():
    r,inventory=idle();served()
    assert set(zones().values())=={'hls'} or (STATE.exists() and read(STATE).get('pending')), 'Zona não restaurada.'
    corpus=read(CORPUS);rows={x['path']:x for x in corpus['objects'][:4]}
    assert len(rows)==4 and corpus['max_attempts']==LIMIT_ATTEMPTS and corpus['max_reserved_bytes']==LIMIT_BYTES
    if STATE.exists():s=read(STATE)
    else:
        max_attempts=6*5*len(rows);max_bytes=6*5*sum(x['bytes']+65536 for x in rows.values())
        assert max_attempts<=LIMIT_ATTEMPTS and max_bytes<=LIMIT_BYTES,'Orçamento insuficiente.'
        s={'pilot':secrets.token_hex(12),'attempts':0,'reserved_bytes':0,'next':0,'pending':None,'status':'running','results':[],'campaign':'W8-plus','order':[list(x) for x in ORDER],'protocol_revision':3,'historical_batch':'5b5e9d7f2784659d515cbd11'}
        d=ROOT/'startup-pilots'/s['pilot'];d.mkdir(parents=True,exist_ok=False)
        save(d/'corpus.json',corpus)
        save(d/'protocol.json',{'order':ORDER,'limit_attempts':LIMIT_ATTEMPTS,'limit_reserved_bytes':LIMIT_BYTES,'network_mode':'https-direct','historical_batch':s['historical_batch'],'static_sha256':{name:hashlib.sha256(CORPUS.with_name(name).read_bytes()).hexdigest() for name in ('startup-plus.html','startup-plus.mjs','startup-plus-corpus.json','network.mjs')},'created_utc':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime())})
        save(STATE,s)
    assert s.get('campaign')=='W8-plus' and s.get('order')==[list(x) for x in ORDER], 'Estado incompatível.'
    directory=ROOT/'startup-pilots'/s['pilot']
    if s['status']!='running':print('Lote encerrado:',s['status'],'|',directory);return
    for i in range(s['next'],len(ORDER)):
        b,c=ORDER[i];trial=f'b{b}-{c}';name=f"startup-plus-{s['pilot']}-{trial}"
        if s['pending']:
            p=s['pending'];assert p['trial']==trial,'Condição pendente divergente';zone=p['zone']
            print('Recuperando somente o registro da condição pendente; não reabrindo a sessão.',flush=True)
        else:
            r,_=idle();assert set(zones().values())=={'hls'},'Cache não restaurado'
            zone='hls' if c=='A' else 'off' if c=='B' else 'lab_'+secrets.token_hex(12)+'_1'
            s['pending']={'trial':trial,'zone':zone,'started_epoch':time.time()};save(STATE,s)
            try:
                if zone!='hls':r.apply_cache(zone)
                observed=zones();assert set(observed.values())=={zone}, 'Zona efetiva divergente'
                save(directory/(trial+'-cache.json'),{'zone':zone,'observed':observed,'utc':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime())})
            except Exception:
                normal(r);s['status']='review';save(STATE,s);raise
            url='http://127.0.0.1:8090/static/startup-plus.html?'+urlencode({'pilot':s['pilot'],'trial':trial,'case':c,'zone':zone,'base_attempts':s['attempts'],'base_reserved':s['reserved_bytes']})
            launch(url)
        print(f'Bloco {b}/8, condição {c}: aguardando download do registro.',flush=True)
        end=time.monotonic()+180;found=None
        while time.monotonic()<end:
            found=next(((p,o) for p,o in downloads(name) if o.get('trial')==trial and o.get('pilot')==s['pilot'] and o.get('ended_utc')),None)
            if found:break
            time.sleep(1)
        if not found:raise RuntimeError('Registro não encontrado. Exporte na página sem iniciar novamente e execute o mesmo comando para registrar. Não abra outra sessão.')
        path,obj=found;target=directory/(trial+'.json');save(target,obj)
        try:good,ledger=valid(obj,s,trial,c,zone,rows,corpus)
        except Exception:
            normal(r);s['status']='review';save(STATE,s);raise
        normal(r);s['attempts']=ledger['attempts'];s['reserved_bytes']=ledger['reserved_bytes'];s['pending']=None;s['results'].append({'trial':trial,'condition':c,'eligible':good,**obj['metrics']});s['next']=i+1;s['status']='running' if good else 'review';save(STATE,s)
        print(f'{trial}: elegível={good} | {obj["metrics"]} | saldo={LIMIT_ATTEMPTS-s["attempts"]} GETs',flush=True)
        if not good:print('Coleta interrompida. Registro preservado:',target);return
    s['status']='complete';save(STATE,s);save(directory/'summary.json',s)
    print('Lote concluído:',directory,'\nResumo:',json.dumps(s['results'],ensure_ascii=False,indent=2))

def export():
    if not STATE.exists():return
    state=read(STATE);d=ROOT/'startup-pilots'/state['pilot']
    if not d.is_dir():return
    save(d/'summary.json',state)
    out=Path.home()/('startup-mais-'+state['pilot']+'.tar.gz');tmp=out.with_suffix('.tmp')
    with tarfile.open(tmp,'w:gz') as tar:tar.add(d,arcname=d.name)
    tmp.replace(out);print('Arquivo:',out,flush=True)

if __name__=='__main__':
    try:
        with (ROOT/'startup-plus.lock').open('a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            try:main()
            finally:export()
    except (Exception,KeyboardInterrupt) as e:raise SystemExit('ERRO: '+str(e))
