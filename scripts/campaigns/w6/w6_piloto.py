#!/usr/bin/env python3
"""W6+ pilot: reuse existing ABR reference and the previously validated CDP driver.
Run in the repository root AFTER the normal runner has stopped. No source edits.
"""
import argparse, fcntl, hashlib, http.client, json, re, shutil, subprocess, sys, threading, time
from datetime import datetime, timezone
from pathlib import Path

p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--workspace',type=Path,default=Path.home()/'.local/state/minicdn/platform-wan')
p.add_argument('--wan-attempts',type=int,required=True)
p.add_argument('--wan-mib',type=int,required=True)
a=p.parse_args()
if not 1<=a.wan_attempts<=300 or not 1<=a.wan_mib<=240: p.error('limites: 300 tentativas / 240 MiB')
repo=Path.cwd().resolve(); root=a.workspace.resolve()
sys.path.insert(0,str(repo/'scripts'))
from experiment import Runner, Job, Pipe, read_json, write_json, utc
from loadgen.hls import master, segments
MIB=1048576
runner=Runner(root)
if not runner.wan or runner.docker.portal_port!=8090: raise SystemExit('Workspace WAN/porta incompatível.')
recipe=read_json(root/'w2-preparation.json',{})
plan=recipe.get('plan',{})
if not recipe.get('ready') or plan.get('play_seconds')!=120 or plan.get('edge')!='edge-02': raise SystemExit('Referência H/I de 120 s não disponível.')
media,version=plan['media_id'],plan['version']
assert all(re.fullmatch('[a-f0-9]{32}',x) for x in (media,version))
prefix=f'/videos/{media}/{version}/'; zone=recipe['zone']; refs=recipe['objects']
if not re.fullmatch(r'lab_[a-f0-9]{24}_1',zone): raise SystemExit('Zona incompatível.')
paths=[prefix+'master.m3u8']
for q in ('360p','480p','720p'):
    base=prefix+q+'/'
    lists=sorted(x for x in refs if x.startswith(base) and x.endswith('.m3u8'))
    ts=sorted(x for x in refs if x.startswith(base) and x.endswith('.ts'))
    if len(lists)!=1 or len(ts)<40: raise SystemExit('Cobertura W6 insuficiente na referência '+q)
    paths+=lists+ts[:40]
if len(set(paths))!=124 or any(x not in refs for x in paths): raise SystemExit('Corpus W6 inválido.')
for x in paths:
    if not 0<refs[x]['bytes']<=16*MIB or not re.fullmatch('[a-f0-9]{64}',refs[x]['sha256']): raise SystemExit('Hash/tamanho de referência inválido.')
if not all((root/e/'cache'/zone).is_dir() for e in ('edge1','edge2')): raise SystemExit('Zona de cache ausente; não houve alteração.')
old=repo.parent/'minicdn-full/evidence/phase05/20261206-campanha-wan-cache-quente/tools/hot-browser-w6-native-cdp.cjs'
node=shutil.which('node.exe')
if not old.is_file() or not node: raise SystemExit('Driver CDP original ou node.exe não encontrado.')
out=Path.home()/('w6mais-piloto-'+str(time.time_ns())); out.mkdir()
print('Evidências:',out,flush=True)
write_json(out/'prepared-paths.json',sorted(paths))
write_json(out/'reference.json',{x:refs[x] for x in paths})
write_json(out/'protocol.json',{'observation_s':65,'marker_s':20,'quality':'720p','zone':zone,'wan_attempts_cap':a.wan_attempts,'wan_bytes_cap':a.wan_mib*MIB,'driver_sha256':hashlib.sha256(old.read_bytes()).hexdigest(),'initial_edge':'observed automatic route; pilot only'})
headers=runner.player_cache_headers(); wan=root/'wan'; seal=wan/'sealed.json'; lease=wan/'lease.json'; meter=wan/'meter.json'
lease_records=[]; token=None; used_attempts=used_bytes=0

def log(name,row):
    with (out/name).open('a') as f: f.write(json.dumps({'utc':utc(),**row},ensure_ascii=False)+'\n')

def read_http(port,path,limit,request_headers=None):
    c=http.client.HTTPConnection('127.0.0.1',port,timeout=30)
    try:
        c.request('GET',path,headers=request_headers or {})
        r=c.getresponse(); h={k.lower():v for k,v in r.getheaders()}
        data=r.read(limit+1)
        if len(data)>limit: raise RuntimeError('Resposta excedeu limite: '+path)
        if h.get('content-length') is not None and int(h['content-length'])!=len(data): raise RuntimeError('Corpo HTTP truncado: '+path)
        return r.status,h,data
    finally: c.close()

def block():
    write_json(seal,{'w6plus':out.name,'utc':utc()})
    code,_,body=read_http(47080,'/_diag/sealed',128)
    if code!=200 or body!=b'sealed\n': raise RuntimeError('Selo WAN não confirmado.')

def close_window():
    global token,used_attempts,used_bytes
    block()
    if token is None: return
    m=read_json(meter,{})
    if m.get('id')==token:
        if m.get('pending'): raise RuntimeError('Medidor pendente; renovação bloqueada.')
        used_attempts+=m['attempts'];used_bytes+=m['bytes']
    lease_records.append({'lease':read_json(lease,{}),'meter':m,'total_attempts':used_attempts,'total_bytes':used_bytes})
    write_json(out/'wan-windows.json',lease_records)
    token=None

def renew():
    global token
    close_window()
    n=min(120,a.wan_attempts-used_attempts); mib=min(120,(a.wan_mib*MIB-used_bytes)//MIB)
    if n<1 or mib<1: raise RuntimeError('Orçamento acumulado autorizado esgotado.')
    m=read_json(meter,{})
    if m.get('pending'): raise RuntimeError('Reserva antiga pendente; não renovada.')
    if lease.exists():
        hist=wan/'history'/('w6plus-'+str(time.time_ns()));hist.mkdir(parents=True)
        shutil.copy2(lease,hist/'lease.json')
        if meter.exists(): shutil.copy2(meter,hist/'meter.json')
        lease.unlink()
    runner.wan_open({'attempts':n,'mib':mib,'seconds':1500})
    token=read_json(lease)['id']; seal.unlink()
    print('Janela autorizada:',n,'tentativas,',mib,'MiB; acumulado anterior:',used_attempts,flush=True)

def ensure_window(expected):
    if token is None: renew()
    s=runner.wan_status()
    if not s['open'] or s['seconds_left']<40 or s['byte_limit']-s['bytes']<expected+65536: renew()
    s=runner.wan_status()
    if not s['open'] or s['byte_limit']-s['bytes']<expected+65536: raise RuntimeError('Objeto não cabe na autorização.')

def visit(port,path,phase,local):
    ref=refs[path]
    code,h,data=read_http(port,path,max(ref['bytes'],65536)+1,headers)
    state=h.get('x-cache-status'); digest=hashlib.sha256(data).hexdigest()
    log('cache.ndjson',{'phase':phase,'port':port,'path':path,'http':code,'cache':state,'bytes':len(data),'sha256':digest,'request_id':h.get('x-request-id')})
    if local and code==412 and state in ('MISS','EXPIRED'): return False
    if code!=200 or state not in (('HIT',) if local else ('HIT','MISS','EXPIRED','REVALIDATED')): raise RuntimeError(f'{phase}: HTTP {code}, cache {state}: {path}')
    if (len(data),digest)!=(ref['bytes'],ref['sha256']): raise RuntimeError('Conteúdo divergiu da referência H/I: '+path)
    if path.endswith('.m3u8'): return data
    return True

def win(path): return subprocess.check_output(['wslpath','-w',str(path)],text=True,timeout=5).strip()
def docker(*args): return subprocess.check_output(['docker',*args],text=True,timeout=35).strip()

def run():
    child=None; stopped=None; job=None; done=threading.Event(); controlled=False
    with (root/'executor.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if runner.docker.dc('ps','-q').stdout.split(): raise RuntimeError('Projeto ainda ativo. Execute ./stop.sh primeiro.')
        if runner.interrupted() or (root/'netem/profile.json').exists(): raise RuntimeError('Há recuperação pendente. Use o executor normal.')
        try:
            controlled=True;runner.status(False)
            runner.clear_cache_selection();runner.docker.metered=True
            runner.docker.dc('up','-d','--no-build','--pull','never',timeout=120)
            runner.inventory=runner.docker.verify();runner.pipe=Pipe(runner.docker)
            deadline=time.monotonic()+40
            while True:
                try:
                    if runner.pipe.call('health').get('status')=='ok':break
                except (OSError,RuntimeError,ValueError): pass
                if time.monotonic()>deadline:raise RuntimeError('Gerador não ficou disponível.')
                time.sleep(.3)
            block(); runner.apply_cache(zone,reuse=True,prepare=True,extended=True)
            print('Verificando cache dos dois Edges sem WAN...',flush=True)
            missing=[]; playlists={}
            for port in (47181,47182):
                for path in paths:
                    value=visit(port,path,'before',True)
                    if value is False:missing.append((port,path))
                print('Edge',port,':',124-sum(p==port for p,_ in missing),'HITs de 124',flush=True)
            write_json(out/'missing.json',missing)
            for i,(port,path) in enumerate(missing,1):
                ensure_window(refs[path]['bytes']);visit(port,path,'fill',False)
                if i%10==0 or i==len(missing):print(f'Reposição {i}/{len(missing)}',flush=True)
            close_window()
            # Full GET confirmation in sealed state; validates bytes as well as HIT.
            for port in (47181,47182):
                for path in paths:
                    value=visit(port,path,'sealed-final',True)
                    if value is False:raise RuntimeError('Cache perdeu validade antes da demanda: '+path)
                    if port==47181 and path.endswith('.m3u8'):playlists[path]=value
            variants=master(playlists[prefix+'master.m3u8'])
            if set(variants)!=set(('360p','480p','720p')):raise RuntimeError('Representações divergentes.')
            for q,v in variants.items():
                path=prefix+v
                segs=list(segments(playlists[path])); chosen=segs[:40]
                if sum(d for _,d in chosen)<80 or any(path.rsplit('/',1)[0]+'/'+n not in paths for n,_ in chosen):raise RuntimeError('Cobertura de 80 s não comprovada.')
            spec={'schema_version':2,'environment':'wan','condition':'A','mode':'exploratory','browser':True,'network_plan':[],'repetitions':1,'load':{'schema_version':1,'name':'w6plus-pilot','seed':530643,'groups':[],'retries':0,'global_limits':{'clients':1,'connections':1,'rps':1,'mib':64,'duration_s':160}}}
            job=Job(root,spec);runner.job=job
            # Fresh catalogue after cache verification. This is preparation, not demand.
            renew();runner.warm_wan_catalogue(job);close_window()
            runner.preflight(job)
            deadline=time.monotonic()+25
            while True:
                dashboard=runner.controller_dashboard(); edges=dashboard.get('edges',[])
                if len(edges)==2 and all(e['process']['state']=='up' and e['delivery']['state']=='up' and not sum(e['sessions'].values()) for e in edges):break
                if time.monotonic()>deadline:raise RuntimeError('Controller não confirmou ambos os Edges livres e disponíveis.')
                time.sleep(.3)
            write_json(out/'before.json',dashboard);before=read_json(meter,{})
            write_json(out/'wan-before.json',before)
            runner.worker=threading.Thread(target=done.wait,daemon=True);runner.worker.start();job.update('running');runner.status()
            print('Piloto iniciado: o driver vai parar o Edge selecionado no segundo 20.',flush=True)
            with (out/'node.log').open('w') as nlog:
                child=subprocess.Popen([node,win(old),win(out),'F','0',media,version],stdout=nlog,stderr=subprocess.STDOUT,stdin=subprocess.DEVNULL)
                start=time.monotonic()
                while child.poll() is None:
                    runner.status();runner.drain();job.check()
                    if time.monotonic()-start>160:raise TimeoutError('Driver excedeu 160 s.')
                    mark=read_json(out/'intervention-request.json',{}) if (out/'intervention-request.json').exists() else {}
                    if mark and stopped is None:
                        if not mark.get('requested') or not 20000<=mark['elapsed_ms']<=22000 or mark.get('edge') not in ('edge-01','edge-02') or mark['position']<=0:raise RuntimeError('Marcador da intervenção inválido.')
                        alt='edge-02' if mark['edge']=='edge-01' else 'edge-01'
                        d=runner.controller_dashboard(); e=next(x for x in d['edges'] if x.get('id',x.get('edge_id'))==alt)
                        if e['process']['state']!='up' or e['delivery']['state']!='up':raise RuntimeError('Alternativa indisponível antes da intervenção.')
                        write_json(out/'before-intervention.json',{'marker':mark,'alternative':alt,'controller':d,'utc':utc()})
                        stopped={'edge-01':'edge1','edge-02':'edge2'}[mark['edge']]
                        cid=runner.docker.ids[stopped]['id']; runner.docker.dc('stop','-t','1',stopped,timeout=12)
                        if docker('inspect','--format','{{.State.Running}}',cid)!='false':raise RuntimeError('Parada não confirmada.')
                        write_json(out/'intervention-observed.json',{'edge':stopped,'observed_down_utc':utc()})
                        print('Falha provocada:',mark['edge'],'→',alt,flush=True)
                    time.sleep(.15)
            if child.returncode:raise RuntimeError('Driver falhou; ver node.log e failure.json.')
            runner.drain();after=read_json(meter,{});write_json(out/'wan-after.json',after)
            if before!=after:raise RuntimeError('Medidor WAN mudou durante a demanda.')
            if not stopped or not (out/'player.json').is_file() or not (out/'run.json').is_file():raise RuntimeError('Evidência incompleta.')
            write_json(out/'controller-after.json',runner.controller_dashboard())
            write_json(out/'pilot-status.json',{'status':'collected','zero_wan_admissions':True,'note':'Elegibilidade e retomada ainda serão auditadas.'})
            job.update('completed',ended_utc=utc())
        except BaseException as exc:
            write_json(out/'pilot-status.json',{'status':'failed','reason':str(exc)})
            if job:job.update('failed',reason=str(exc),ended_utc=utc())
            raise
        finally:
            try:
                if child and child.poll() is None:
                    # Original CDP driver records the PID of its dedicated Chrome.
                    f=out/'controls.ndjson'
                    if f.exists():
                        for row in f.read_text().splitlines():
                            try:r=json.loads(row)
                            except ValueError:continue
                            if r.get('action')=='chrome' and type(r.get('pid')) is int:
                                subprocess.run(['taskkill.exe','/PID',str(r['pid']),'/T','/F'],timeout=12,check=False,capture_output=True);break
                    child.terminate();child.wait(timeout=10)
                if controlled:
                    close_window()
                    if stopped:
                        runner.docker.dc('start',stopped,timeout=35);runner.inventory=runner.docker.verify()
                        write_json(out/'restored-edge.json',{'edge':stopped,'both_edges_verified':True,'utc':utc()})
                    for service in ('wan','edge1','edge2'):
                        (out/(service+'.log')).write_text(runner.docker.dc('logs','--no-color','--no-log-prefix',service,timeout=25).stdout)
            finally:
                done.set()
                if runner.worker:runner.worker.join(timeout=2)
                runner.worker=None
                try:
                    if controlled:
                        try:
                            runner.clear_cache_selection();runner.status(False)
                            if runner.pipe:runner.pipe.close()
                        finally:
                            runner.docker.stop()
                finally:
                    if job and job.root.exists():shutil.copytree(job.root,out/'browser-job',dirs_exist_ok=True)
                    archive=shutil.make_archive(str(out),'gztar',root_dir=out)
                    print('Arquivo:',archive,flush=True)

if __name__=='__main__': run()
