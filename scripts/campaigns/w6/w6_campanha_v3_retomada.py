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
p.add_argument('--max-missing',type=int,default=0,help='Máximo acumulado de reposições nesta retomada; padrão zero.')
p.add_argument('--resume-from',type=Path,required=True,help='Diretório original da campanha interrompida (não o tar.gz).')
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
# Preserve the interrupted acquisition and its exact evidence. Never infer validity from exit status alone.
previous=a.resume_from.expanduser().resolve()
if not previous.is_dir() or previous==campaign: raise SystemExit('Diretório de retomada inexistente/inválido.')
prior_protocol=read_json(previous/'protocol.json',{})
for k,v in {'schedule':schedule,'quality':'720p','observation_s':65,'marker_s':20,'zone':zone}.items():
    if prior_protocol.get(k)!=v: raise SystemExit('Protocolo anterior divergente: '+k)
if read_json(previous/'reference.json',{})!={x:refs[x] for x in paths}: raise SystemExit('Referência anterior divergente.')
if read_json(previous/'prepared-paths.json',[])!=sorted(paths): raise SystemExit('Corpus anterior divergente.')
if read_json(previous/'campaign-status.json',{}).get('status')!='interrupted': raise SystemExit('A campanha anterior não consta como interrompida.')
completed=[]
for item in schedule:
    name=f"b{item['block']:02d}-{item['condition']}"
    old=previous/name
    if read_json(old/'trial-status.json',{}).get('status')!='collected':break
    if read_json(old/'treatment.json',{})!=item:raise SystemExit('Tratamento anterior divergente: '+name)
    required=['player.json','run.json','network.json','positions.ndjson','wan-before.json','wan-after.json','intervention-request.json']
    if item['condition']!='A':required+=['intervention-observed.json','restored-edge.json']
    if not all((old/x).is_file() for x in required):raise SystemExit('Evidência anterior incompleta: '+name)
    if read_json(old/'wan-before.json')!=read_json(old/'wan-after.json'):raise SystemExit('Medidor WAN anterior divergente: '+name)
    completed.append(name)
if not completed or len(completed)==len(schedule):raise SystemExit('Retomada exige um prefixo coletado e sessões pendentes.')
# Include the full prior acquisition, including its failed attempt and cleanup logs.
shutil.copytree(previous,campaign/'previous-run')
for name in completed:shutil.copytree(previous/name,campaign/name)
write_json(campaign/'resume.json',{'source':str(previous),'previous_status':read_json(previous/'campaign-status.json'), 'preserved_collected':completed,'pending':len(schedule)-len(completed),'utc':utc(),'note':'Coleta retomada após interrupção; bloco atravessando pausa deve ser identificado na auditoria. Orçamento desta retomada separado do anterior.'})
print('Sessões anteriores preservadas:',', '.join(completed),'| restantes:',len(schedule)-len(completed),flush=True)
headers=runner.player_cache_headers(); wan=root/'wan'; seal=wan/'sealed.json'; lease=wan/'lease.json'; meter=wan/'meter.json'
lease_records=[]; token=None; used_attempts=used_bytes=0; replaced_objects=0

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

def prepare_cache(phase,report=False):
    """Refresh only unavailable objects, strictly before the browser demand gate."""
    global replaced_objects
    if runner.worker is not None and runner.worker.is_alive():raise RuntimeError('Reposição proibida com demanda ativa.')
    close_window()
    for retry in range(3):
        missing=[];playlists={}
        for port in (47181,47182):
            for path in paths:
                value=visit(port,path,phase+'-sealed-check',True)
                if value is False:missing.append((port,path))
                elif port==47181 and path.endswith('.m3u8'):playlists[path]=value
            if report:print('Edge',port,':',124-sum(p==port for p,_ in missing),'HITs de 124',flush=True)
        log('preparation.ndjson',{'phase':phase,'pass':retry+1,'missing':missing,'replaced_total':replaced_objects})
        if not missing:return playlists
        if retry==2:raise RuntimeError('Cache não se manteve íntegro após duas reposições seletivas.')
        if replaced_objects+len(missing)>a.max_missing:raise RuntimeError(f'Reposição acumulada excederia limite: {replaced_objects}+{len(missing)} > {a.max_missing}.')
        print(f'{phase}: renovando somente {len(missing)} objetos; acumulado anterior {replaced_objects}.',flush=True)
        try:
            for i,(port,path) in enumerate(missing,1):
                ensure_window(refs[path]['bytes']);visit(port,path,phase+'-fill',False)
                replaced_objects+=1
                if i%10==0 or i==len(missing):print(f'Reposição {i}/{len(missing)}',flush=True)
        finally:
            close_window()
    raise RuntimeError('Preparação não confirmada.')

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
        prepare_cache('pre-trial')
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
                    # Chrome startup can be slow; recheck cache before the catalogue and demand gate.
                    prepare_cache('chrome-ready')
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
            playlists=prepare_cache('initial',report=True)
            variants=master(playlists[prefix+'master.m3u8'])
            if set(variants)!=set(('360p','480p','720p')):raise RuntimeError('Representações divergentes.')
            for q,v in variants.items():
                path=prefix+v
                segs=list(segments(playlists[path])); chosen=segs[:40]
                if sum(d for _,d in chosen)<80 or any(path.rsplit('/',1)[0]+'/'+n not in paths for n,_ in chosen):raise RuntimeError('Cobertura de 80 s não comprovada.')
            for item in schedule:
                name=f"b{item['block']:02d}-{item['condition']}"
                if name in completed:continue
                one_trial(item)
            write_json(campaign/'campaign-status.json',{'status':'collected','sessions':len(schedule),'preserved_sessions':len(completed),'new_sessions':len(schedule)-len(completed),'replaced_objects_this_resume':replaced_objects,'note':'A classificação final depende de auditoria de eventos, cache e recuperação.'})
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
