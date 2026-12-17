#!/usr/bin/env python3
"""W6+ campaign: 5 blocks, 3 treatments, instrumented buffer.
Run in the repository root AFTER the normal runner has stopped. No source edits.
"""
import base64, zlib, uuid, argparse, fcntl, hashlib, http.client, json, re, shutil, subprocess, sys, threading, time
from datetime import datetime, timezone
from pathlib import Path

p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--workspace',type=Path,default=Path.home()/'.local/state/minicdn/platform-wan')
p.add_argument('--wan-attempts',type=int,required=True)
p.add_argument('--wan-mib',type=int,required=True)
p.add_argument('--blocks',type=int,default=5,choices=range(1,6))
p.add_argument('--max-missing',type=int,default=0,help='Máximo de objetos ausentes/expirados que poderão ser repostos; padrão zero.')
a=p.parse_args()
if not 1<=a.wan_attempts<=300 or not 1<=a.wan_mib<=240 or not 0<=a.max_missing<=248: p.error('limites: 300 tentativas / 240 MiB / 248 objetos')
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
node=shutil.which('node.exe')
if not node: raise SystemExit('node.exe não encontrado.')
campaign=Path.home()/('w6mais-campanha-'+str(time.time_ns())); campaign.mkdir(); out=campaign
print('Evidências:',out,flush=True)

new_driver=campaign/'w6-driver.cjs'
new_driver.write_bytes(zlib.decompress(base64.b64decode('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')))
subprocess.run([node,'--check',subprocess.check_output(['wslpath','-w',str(new_driver)],text=True,timeout=5).strip()],check=True,timeout=40)
write_json(campaign/'prepared-paths.json',sorted(paths))
write_json(campaign/'reference.json',{x:refs[x] for x in paths})
# Predeclared order; alternate control's initial edge to reduce node imbalance.
orders=[('A','F12','F21'),('F21','A','F12'),('F12','F21','A'),('A','F21','F12'),('F12','A','F21')]
schedule=[{'block':i,'condition':c,'initial_edge':('edge-01' if c=='F12' or c=='A' and i%2 else 'edge-02')} for i,order in enumerate(orders[:a.blocks],1) for c in order]
write_json(campaign/'protocol.json',{'schedule':schedule,'quality':'720p','observation_s':65,'marker_s':20,'zone':zone,'wan_attempts_cap':a.wan_attempts,'wan_bytes_cap':a.wan_mib*MIB,'max_missing':a.max_missing,'driver_sha256':hashlib.sha256(new_driver.read_bytes()).hexdigest(),'direction':'RR reservations released before demand; actual route checked','buffer':'contiguous buffered seconds ahead, raw ranges and position sampled every ~380 ms','pilot_excluded':True})
headers=runner.player_cache_headers(); wan=root/'wan'; seal=wan/'sealed.json'; lease=wan/'lease.json'; meter=wan/'meter.json'
lease_records=[]; token=None; used_attempts=used_bytes=0

def log(name,row):
    with (out/name).open('a') as f: f.write(json.dumps({'utc':utc(),**row},ensure_ascii=False)+'\n')

def read_http(port,path,limit,request_headers=None,timeout=30):
    c=http.client.HTTPConnection('127.0.0.1',port,timeout=timeout)
    try:
        c.request('GET',path,headers=request_headers or {})
        r=c.getresponse(); h={k.lower():v for k,v in r.getheaders()}
        data=r.read(limit+1)
        if len(data)>limit: raise RuntimeError('Resposta excedeu limite: '+path)
        if h.get('content-length') is not None and int(h['content-length'])!=len(data): raise RuntimeError('Corpo HTTP truncado: '+path)
        return r.status,h,data
    finally: c.close()

def mark_sealed():
    write_json(seal,{'w6plus':out.name,'utc':utc()})

def block(wait_s=60):
    # Fail closed: the seal exists throughout readiness checks, including startup.
    mark_sealed()
    deadline=time.monotonic()+wait_s
    while True:
        try:
            code,_,body=read_http(47080,'/_diag/sealed',128,timeout=min(10,max(0.2,deadline-time.monotonic())))
            if code==200 and body==b'sealed\n': return
            if code not in (502,503,504):
                raise RuntimeError(f'Selo WAN não confirmado: HTTP {code}, corpo {body!r}.')
            detail=f'HTTP {code}'
        except (OSError,http.client.HTTPException) as exc:
            detail=f'{type(exc).__name__}: {exc}'
        log('gateway-readiness.ndjson',{'detail':detail,'seal_exists':seal.exists()})
        if time.monotonic()>=deadline:
            raise RuntimeError('Gateway WAN não confirmou o selo: '+detail)
        time.sleep(min(.5,max(0,deadline-time.monotonic())))

def close_window():
    global token,used_attempts,used_bytes
    block()
    if token is None: return
    m=read_json(meter,{})
    if m.get('id')!=token: raise RuntimeError('Medidor WAN não corresponde à janela autorizada.')
    if m.get('id')==token:
        if m.get('pending'): raise RuntimeError('Medidor pendente; renovação bloqueada.')
        used_attempts+=m['attempts'];used_bytes+=m['bytes']
    lease_records.append({'lease':read_json(lease,{}),'meter':m,'total_attempts':used_attempts,'total_bytes':used_bytes})
    write_json(campaign/'wan-windows.json',lease_records)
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


def control_api(path,method='GET',payload=None):
    c=http.client.HTTPConnection('127.0.0.1',8090,timeout=8)
    try:
        h={'X-MiniCDN-Control':'1','Origin':'http://127.0.0.1:8090'}
        body=None if payload is None else json.dumps(payload)
        if body is not None:h['Content-Type']='application/json'
        c.request(method,path,body=body,headers=h); r=c.getresponse(); raw=r.read(65537)
        if len(raw)>65536 or not 200<=r.status<300: raise RuntimeError(f'Controller {method} {path}: HTTP {r.status} {raw[:300]!r}')
        return json.loads(raw) if raw else None
    finally:c.close()

def wait_idle(timeout=45):
    deadline=time.monotonic()+timeout
    while True:
        d=runner.controller_dashboard(); edges=d.get('edges',[])
        if len(edges)==2 and d.get('catalogue_age_s') is not None and all(e['process']['state']=='up' and e['delivery']['state']=='up' and not sum(e['sessions'].values()) for e in edges):return d
        if time.monotonic()>deadline:raise RuntimeError('Dois Edges elegíveis e sem sessões não confirmados.')
        time.sleep(.35)

def prime(desired):
    # Standard RR policy advances via real allocation, then normal release.
    # Stop after seeing the opposite edge. No media request is issued.
    for n in range(2):
        rid=str(uuid.uuid4()); result=control_api('/api/sessions','POST',{'run_id':rid,'media_id':media,'version':version,'profile':'720p','policy':'round-robin','seed':int(rid.replace('-','')[:12],16),'target':None})
        sid=result.get('session_id'); edge=result.get('edge_id')
        if not re.fullmatch('[a-f0-9]{32}',sid or ''):raise RuntimeError('Reserva RR inválida.')
        try:
            if edge not in ('edge-01','edge-02') or result.get('policy')!='round-robin':raise RuntimeError('Rota de preparação inválida.')
        finally:
            control_api('/api/sessions/'+sid,'DELETE')
            log('priming.ndjson',{'run_id':rid,'session_id':sid,'edge':edge,'released':True,'desired_next':desired})
        if edge!=desired:return
    raise RuntimeError('Cursor RR não alternou; direção não será forçada.')

def one_trial(item):
    global out
    out=campaign/f"b{item['block']:02d}-{item['condition']}";out.mkdir()
    treatment=item['condition'];desired=item['initial_edge']
    write_json(out/'treatment.json',item);shutil.copy2(campaign/'prepared-paths.json',out/'prepared-paths.json')
    child=None;stopped=None;job=None;done=threading.Event();marked=False
    print(f"\nBloco {item['block']} | {treatment} | inicial {desired}",flush=True)
    try:
        block()
        # No rewarming between treatments: verify all bodies and hashes locally.
        for port in (47181,47182):
            for path in paths:
                if visit(port,path,'pre-trial',True) is False:raise RuntimeError('Cache expirou durante a campanha: '+path)
        spec={'schema_version':2,'environment':'wan','condition':'A','mode':'exploratory','browser':True,'network_plan':[],'repetitions':1,'load':{'schema_version':1,'name':'w6plus-campaign','seed':530643,'groups':[],'retries':0,'global_limits':{'clients':1,'connections':1,'rps':1,'mib':64,'duration_s':160}}}
        job=Job(root,spec);runner.job=job
        # Keep WAN sealed while the host Chrome starts. A slow host launch must not age the catalogue.
        runner.preflight(job)
        runner.status()
        before=None; demand_start=None
        print('Iniciando Chrome; WAN permanece selada até o CDP estar pronto.',flush=True)
        with (out/'node.log').open('w') as nlog:
            child=subprocess.Popen([node,win(new_driver),win(out),('A' if treatment=='A' else 'F'),'0',media,version],stdout=nlog,stderr=subprocess.STDOUT,stdin=subprocess.DEVNULL)
            start=time.monotonic()
            while child.poll() is None:
                if demand_start is None:
                    if time.monotonic()-start>300:raise TimeoutError('Inicialização do Chrome excedeu 300 s.')
                    if not (out/'chrome-ready.json').is_file():
                        time.sleep(.2)
                        continue
                    print('Chrome pronto. Atualizando catálogo antes de liberar a navegação.',flush=True)
                    # No worker yet: wan_open explicitly requires an idle executor.
                    renew();runner.warm_wan_catalogue(job);close_window()
                    deadline=time.monotonic()+25
                    while True:
                        dashboard=runner.controller_dashboard(); edges=dashboard.get('edges',[])
                        age=dashboard.get('catalogue_age_s')
                        if len(edges)==2 and age is not None and all(e['process']['state']=='up' and e['delivery']['state']=='up' and not sum(e['sessions'].values()) for e in edges):break
                        if time.monotonic()>deadline:raise RuntimeError('Controller não confirmou catálogo e ambos os Edges disponíveis.')
                        time.sleep(.3)
                    prime(desired)
                    dashboard=wait_idle()
                    write_json(out/'before.json',dashboard);before=read_json(meter,{})
                    write_json(out/'wan-before.json',before)
                    runner.worker=threading.Thread(target=done.wait,daemon=True);runner.worker.start();job.update('running');runner.status()
                    demand_start=time.monotonic()
                    write_json(out/'catalog-ready.json',{'utc':utc(),'wan_sealed':True,'catalogue_age_s':age})
                    print('WAN selada. '+('Controle sem desligamento.' if treatment=='A' else 'Intervenção após 20 s de playing.'),flush=True)
                runner.status();runner.drain();job.check()
                if time.monotonic()-demand_start>160:raise TimeoutError('Driver excedeu 160 s após liberação.')
                mark=read_json(out/'intervention-request.json',{}) if (out/'intervention-request.json').exists() else {}
                if mark and not marked:
                    if not 20000<=mark['elapsed_ms']<=22000 or mark.get('edge')!=desired or mark['position']<=0 or bool(mark.get('requested'))!=(treatment!='A'):
                        raise RuntimeError('Marcador/direção divergente: '+str(mark))
                    marked=True
                    if treatment!='A':
                        alt='edge-02' if mark['edge']=='edge-01' else 'edge-01'
                        d=runner.controller_dashboard(); e=next(x for x in d['edges'] if x.get('id',x.get('edge_id'))==alt)
                        if e['process']['state']!='up' or e['delivery']['state']!='up':raise RuntimeError('Alternativa indisponível antes da intervenção.')
                        write_json(out/'before-intervention.json',{'marker':mark,'alternative':alt,'controller':d,'utc':utc()})
                        stopped={'edge-01':'edge1','edge-02':'edge2'}[mark['edge']]
                        cid=runner.docker.ids[stopped]['id']; write_json(out/'stop-command.json',{'utc':utc(),'edge':stopped}); runner.docker.dc('stop','-t','1',stopped,timeout=12)
                        if docker('inspect','--format','{{.State.Running}}',cid)!='false':raise RuntimeError('Parada não confirmada.')
                        write_json(out/'intervention-observed.json',{'edge':stopped,'observed_down_utc':utc(),'docker_finished_at':docker('inspect','--format','{{.State.FinishedAt}}',cid)})
                        print('Falha provocada:',mark['edge'],'→',alt,flush=True)
                time.sleep(.15)
        if child.returncode:
            info=read_json(out/'play-failure.json',{})
            raise RuntimeError('Driver falhou: '+str(info.get('status') or 'ver play-diagnostic.ndjson e control-http.ndjson.'))
        runner.drain();after=read_json(meter,{});write_json(out/'wan-after.json',after)
        if before is None or before!=after or not seal.exists():raise RuntimeError('Medidor WAN ausente ou mudou durante a demanda.')
        if not marked or (treatment!='A' and not stopped) or not (out/'player.json').is_file() or not (out/'run.json').is_file():raise RuntimeError('Evidência incompleta.')
        player=read_json(out/'player.json',{}); net=read_json(out/'network.json',[]); run_info=read_json(out/'run.json',{})
        if player.get('selection',{}).get('source_id')!=desired or player.get('quality')!='720p' or run_info.get('blocked')!=0:
            raise RuntimeError('Seleção, qualidade ou isolamento do navegador divergente.')
        if not any(r.get('finished') and r.get('status')==200 and r.get('url','').endswith('.ts') for r in net):raise RuntimeError('Nenhum segmento concluído.')
        write_json(out/'controller-after.json',runner.controller_dashboard())
        write_json(out/'trial-status.json',{'status':'collected','zero_wan_admissions':True,'note':'Elegibilidade e retomada ainda serão auditadas.'})
        job.update('completed',ended_utc=utc())
    except BaseException as exc:
        write_json(out/'trial-status.json',{'status':'failed','reason':str(exc)})
        if job:
            job.update('failed',reason=str(exc),ended_utc=utc())
            try:write_json(out/'controller-failure.json',runner.controller_dashboard())
            except Exception as e:log('diagnostic-errors.ndjson',{'error':str(e)})
        raise
    finally:
        try:
            if child and child.poll() is None:
                f=out/'controls.ndjson'
                if f.exists():
                    for row in f.read_text().splitlines():
                        try:r=json.loads(row)
                        except ValueError:continue
                        if r.get('action')=='chrome' and type(r.get('pid')) is int:
                            subprocess.run(['taskkill.exe','/PID',str(r['pid']),'/T','/F'],timeout=12,check=False,capture_output=True);break
                child.terminate();child.wait(timeout=10)
        finally:
            done.set()
            if runner.worker:runner.worker.join(timeout=2)
            runner.worker=None
            try:
                close_window()
            finally:
                if stopped:
                    runner.docker.dc('start',stopped,timeout=35);runner.inventory=runner.docker.verify()
                    write_json(out/'restored-edge.json',{'edge':stopped,'both_edges_verified':True,'utc':utc()})
                if job and job.root.exists():shutil.copytree(job.root,out/'browser-job',dirs_exist_ok=True)
                runner.status()
    wait_idle()
    print('Sessão coletada; auditoria final pendente.',flush=True)

def run():
    controlled=False
    with (root/'executor.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if runner.docker.dc('ps','-q').stdout.split(): raise RuntimeError('Projeto ainda ativo. Execute ./stop.sh primeiro.')
        if runner.interrupted() or (root/'netem/profile.json').exists(): raise RuntimeError('Há recuperação pendente. Use o executor normal.')
        try:
            controlled=True;runner.status(False)
            mark_sealed()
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
            print('Aguardando confirmação HTTP do gateway WAN selado...',flush=True)
            block(); runner.apply_cache(zone,reuse=True,prepare=True,extended=True)
            print('Verificando cache dos dois Edges sem WAN...',flush=True)
            missing=[]; playlists={}
            for port in (47181,47182):
                for path in paths:
                    value=visit(port,path,'before',True)
                    if value is False:missing.append((port,path))
                print('Edge',port,':',124-sum(p==port for p,_ in missing),'HITs de 124',flush=True)
            write_json(out/'missing.json',missing)
            if len(missing)>a.max_missing:
                raise RuntimeError(f'{len(missing)} objetos ausentes/expirados; limite autorizado {a.max_missing}. Nenhuma reposição iniciada.')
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
            for item in schedule:
                one_trial(item)
            write_json(campaign/'campaign-status.json',{'status':'collected','sessions':len(schedule),'note':'A classificação final depende de auditoria de eventos, cache e recuperação.'})
        except BaseException as exc:
            write_json(campaign/'campaign-status.json',{'status':'interrupted','reason':str(exc),'utc':utc()})
            raise
        finally:
            original_error=sys.exc_info()[0] is not None
            cleanup_errors=[]
            def cleanup(label,action):
                try: action()
                except Exception as exc:
                    cleanup_errors.append({'step':label,'error':repr(exc),'utc':utc()})
                    print('Encerramento:',label,repr(exc),flush=True)
            try:
                if controlled:
                    cleanup('write-seal',mark_sealed)
                    # An unopened window requires no final accounting. Do not
                    # block diagnostics on another gateway probe during startup failure.
                    if token is not None: cleanup('close-window',close_window)
                    cleanup('compose-ps',lambda:(campaign/'docker-ps.txt').write_text(runner.docker.dc('ps','-a',timeout=20).stdout))
                    for service in ('wan','ingress','generator','edge1','edge2','portal'):
                        cleanup('logs-'+service,lambda service=service:(campaign/(service+'.log')).write_text(runner.docker.dc('logs','--no-color','--no-log-prefix',service,timeout=35).stdout))
                    cleanup('clear-cache-selection',runner.clear_cache_selection)
                    cleanup('status-offline',lambda:runner.status(False))
                    if runner.pipe: cleanup('close-pipe',runner.pipe.close)
                    cleanup('stop-docker',runner.docker.stop)
                    if cleanup_errors: write_json(campaign/'cleanup-errors.json',cleanup_errors)
            finally:
                archive=shutil.make_archive(str(campaign),'gztar',root_dir=campaign)
                print('Arquivo:',archive,flush=True)
            if cleanup_errors and not original_error:
                raise RuntimeError('Encerramento incompleto; ver cleanup-errors.json.')

if __name__=='__main__': run()
