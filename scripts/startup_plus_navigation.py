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
        for p in [*root.glob(name+'*.json'),*root.glob('startup-recovered*.json')]:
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


import threading, shutil, argparse
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlsplit,parse_qs
from datetime import datetime, timezone
BRIDGE=None
PORT=18781
PILOT='f10d3a31f62291c1237bec1c'
OLD_STATE_SHA='2b22949db1253139e0fb474830671c62f3acb2ba5736e4e264afcff91af00cb0'
OLD_SCRIPT_SHA='ec121c31192d5340ba0a02610e20742cf3bbfad0d8918e0f7eac646303fb7750'
OLD_JS_SHA='2233ca0b51f5ca7d4ec7573c4856a68c04f3f4e9097764f291f813e3323ef7ff'
OLD_RECORD_SHA={'b3-D-cache.json': '4f2822728a5b1ff3f159e8c54e5bf644dfaa77464c4c17affd53e995ba369105', 'b3-C.json': '62c02592ada26c40e681a6a07985ef2905f6e47d2a3791bd378a5e0a0bc7a3c9', 'b3-B.json': '58df8963e3c67168a60f23455e0dd39efceebd07c8f8bb65827b0a378b92b1bf', 'b3-A.json': '144e4b0cf29c783c9080a79951b0c25660d54bbd339ce28da85f03534512e4f0', 'b3-D.json': 'da7422c84afb2b3f1cfde1b424d640757c14864879229e85f76a3ffbbaf34557', 'b3-A-cache.json': '39a056bddd89f250c8c3c2b4ec13ebcc9041cb30da624e23a72acfca12f41410', 'b3-C-cache.json': '27333fc2a233da2cd470ed727a68713f0305d1d0592aef0c4d2d6331274ffc62', 'b3-B-cache.json': '846b11aeb84fef4a0eca439ac17a9cf7c8c183adb86628d38a79799b560e2be1'}

def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def utc():return datetime.now(timezone.utc).isoformat()
class Bridge:
    def __init__(self,directory):
        self.directory=directory; self.token=secrets.token_hex(16);self.base=f'http://127.0.0.1:{PORT}/{self.token}/';self.current=None;self.finished=False;self.opened=False;self.lock=threading.Lock();self.browser_ready=threading.Event()
        (directory/'bridge-inbox').mkdir(exist_ok=True)
        owner=self
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args):pass
            def send(self,status,obj,html=False):
                data=obj.encode() if html else json.dumps(obj).encode(); self.send_response(status);self.send_header('Content-Type','text/html; charset=utf-8' if html else 'application/json');self.send_header('Content-Length',str(len(data)));self.send_header('Cache-Control','no-store');self.send_header('Access-Control-Allow-Origin','http://127.0.0.1:8090');self.send_header('Access-Control-Allow-Methods','GET, POST, OPTIONS');self.send_header('Access-Control-Allow-Headers','Content-Type');self.send_header('Access-Control-Allow-Private-Network','true');self.end_headers();
                try:self.wfile.write(data)
                except (BrokenPipeError,ConnectionResetError):pass
            def route(self):
                p=urlsplit(self.path); prefix='/'+owner.token+'/';return (p.path[len(prefix):] if p.path.startswith(prefix) else None),parse_qs(p.query)
            def do_OPTIONS(self):
                path,_=self.route();self.send(200 if path in ('ready','record','next') and self.headers.get('Origin')=='http://127.0.0.1:8090' else 403,{})
            def do_GET(self):
                path,q=self.route()
                if path=='':
                    self.send(200,'''<!doctype html><meta charset="utf-8"><title>MiniCDN W8</title><h2>W8 — coleta em uma única aba</h2><p id="msg">Mantenha esta aba visível.</p><script>
const msg=document.querySelector('#msg');
async function run(){
 try {
  if(location.hash.startsWith('#record=')){
   const raw=decodeURIComponent(location.hash.slice(8));
   const r=await fetch('record',{method:'POST',headers:{'Content-Type':'application/json'},body:raw,cache:'no-store'});
   if(!r.ok)throw Error('Falha ao gravar registro: HTTP '+r.status);
   history.replaceState(null,'',location.pathname);msg.textContent='Registro recebido. Aguardando próxima condição.';
  }
  for(;;){if(document.visibilityState==='visible'){
   const r=await fetch('next',{cache:'no-store'});if(!r.ok)throw Error('HTTP '+r.status);const j=await r.json();
   if(j.url){location.replace(j.url);return;}if(j.done){msg.textContent='Campanha encerrada.';return;}
  }await new Promise(r=>setTimeout(r,700));}
 }catch(e){msg.textContent=String(e)+' — consulte o terminal. Se houver registro, use o botão abaixo.';
  if(location.hash.startsWith('#record=')){const a=document.createElement('a');a.textContent='Salvar JSON';a.download='startup-recovered.json';a.href=URL.createObjectURL(new Blob([decodeURIComponent(location.hash.slice(8))],{type:'application/json'}));document.body.append(a);}
 }
}run();</script>''',True);return
                if path not in ('next','ready'):self.send(404,{});return
                with owner.lock:
                    c=owner.current; trial=q.get('trial',[''])[0];zone=q.get('zone',[''])[0];after=q.get('after',[''])[0]
                    if path=='next':owner.browser_ready.set()
                    if path=='ready':obj={'ready':bool(c and (trial,zone)==(c['trial'],c['zone']) and not c['file'].exists())}
                    else:obj={'done':owner.finished,'url':c['url'] if c and not c['file'].exists() and (trial,after)!=(c['trial'],c['zone']) else None}
                self.send(200,obj)
            def do_POST(self):
                path,_=self.route()
                if path!='record' or self.headers.get('Origin')!=f'http://127.0.0.1:{PORT}':self.send(403,{});return
                try:
                    n=int(self.headers.get('Content-Length','0'));assert 0<n<=524288;obj=json.loads(self.rfile.read(n));assert isinstance(obj,dict)
                    with owner.lock:
                        c=owner.current;assert c and (obj.get('pilot'),obj.get('trial'),obj.get('zone'))==(PILOT,c['trial'],c['zone']) and obj.get('ended_utc')
                        if c['file'].exists():assert read(c['file'])==obj
                        else:save(c['file'],obj)
                    self.send(200,{'stored':True})
                except Exception:self.send(409,{'stored':False})
        self.server=ThreadingHTTPServer(('127.0.0.1',PORT),Handler); self.server.daemon_threads=True
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
    def file(self,trial,zone):
        assert all(x.isalnum() or x in '-_' for x in trial+zone);return self.directory/'bridge-inbox'/f'{trial}-{zone}.json'
    def publish(self,url,trial,zone):
        with self.lock:self.current={'url':url+'&'+urlencode({'bridge':self.base,'retry':1,'transport':'navigation-v3'}),'trial':trial,'zone':zone,'file':self.file(trial,zone)}
        if not self.opened:launch(self.base);self.opened=True
    def close(self):
        self.finished=True;self.server.shutdown();self.server.server_close()

def authorize(s,directory,rows,corpus):
    if s.get('resume_w8_v2'):return s
    assert sha(STATE)==OLD_STATE_SHA and s['pilot']==PILOT and s['status']=='review' and s['next']==4 and s['pending'] is None, 'Estado diferente do TAR auditado. Não alterado.'
    assert sha(Path(__file__).with_name('startup_plus.py'))==OLD_SCRIPT_SHA,'Executor original mudou.'
    assert all(sha(directory/n)==h for n,h in OLD_RECORD_SHA.items()),'Registros originais divergentes.'
    ledger={'pilot':PILOT,'attempts':0,'reserved_bytes':0}
    for trial in ('b3-B','b3-A','b3-C','b3-D'):
        obj=read(directory/(trial+'.json'));good,l=valid(obj,ledger,trial,trial[-1],obj['zone'],rows,corpus);assert good==(trial!='b3-D');ledger.update(l)
    assert (ledger['attempts'],ledger['reserved_bytes'])==(s['attempts'],s['reserved_bytes'])
    failed=read(directory/'b3-D.json');assert failed['reason']=='Página deixou de estar visível' and not failed['requests'] and len(failed['admissions'])==1
    remaining=ORDER[3:];a=s['attempts']+sum(8 if c=='D' else 4 for _,c in remaining);b=s['reserved_bytes']+sum((2 if c=='D' else 1)*sum(x['bytes']+65536 for x in rows.values()) for _,c in remaining);assert a<=LIMIT_ATTEMPTS and b<=LIMIT_BYTES
    archive=directory/'excluded'/'b3-D-hidden';archive.mkdir(parents=True,exist_ok=True)
    for name in ('b3-D.json','b3-D-cache.json','summary.json'):shutil.copy2(directory/name,archive/name)
    shutil.copy2(STATE,archive/'state-before.json')
    record={'utc':utc(),'reason':'Página oculta durante preparo D; sem demanda. Repetição única autorizada.','old_state_sha256':OLD_STATE_SHA,'old_js_sha256':OLD_JS_SHA,'new_js_sha256':sha(CORPUS.with_name('startup-plus.mjs')),'old_records_sha256':OLD_RECORD_SHA,'attempts_preserved':s['attempts'],'reserved_bytes_preserved':s['reserved_bytes'],'worst_case_attempts':a,'worst_case_reserved_bytes':b,'transport':'uma aba, ponte HTTP loopback, mesma regra de visibilidade e revisão de medição 3','retry_trial':'b3-D'}
    save(directory/'resume-w8.json',record);s['excluded_results']=[s['results'][-1]];s['results']=s['results'][:-1];s['next']=3;s['status']='running';s['resume_w8_v2']=True;save(STATE,s);return s


def find_record(directory,s,trial,zone):
    p=directory/'bridge-inbox'/f'{trial}-{zone}.json'
    candidates=[]
    if p.exists():candidates.append((p,read(p)))
    candidates.extend(downloads(f"startup-plus-{s['pilot']}-{trial}"))
    return next(((p,o) for p,o in candidates if (o.get('pilot'),o.get('trial'),o.get('zone'))==(s['pilot'],trial,zone) and o.get('ended_utc')),None)

def abandon_missing_b3d(s,directory,rows,r):
    p=s.get('pending');assert p and p['trial']=='b3-D' and s['next']==3 and len(s['results'])==3 and all(x['eligible'] for x in s['results']), 'Somente a condição B3-D pendente pode ser recuperada desta forma.'
    assert not s.get('navigation_v3_abandoned'), 'Recuperação sem registro já utilizada; não repetir.'
    assert not find_record(directory,s,p['trial'],p['zone']), 'Registro encontrado: importe normalmente.'
    # Conservative upper bound: four distinct warm objects and at most four demand GETs of maximum size.
    sizes=[x['bytes']+65536 for x in rows.values()];a=8;b=sum(sizes)+4*max(sizes)
    assert s['attempts']+a<=LIMIT_ATTEMPTS and s['reserved_bytes']+b<=LIMIT_BYTES
    archive=directory/'excluded'/('b3-D-no-record-'+p['zone']);archive.mkdir(parents=True,exist_ok=False)
    shutil.copy2(STATE,archive/'state-before.json')
    if (directory/'b3-D-cache.json').exists():shutil.copy2(directory/'b3-D-cache.json',archive/'b3-D-cache.json')
    note={'utc':utc(),'pending':p,'reason':'Ponte anterior não recebeu registro; execução e consumo reais desconhecidos. Reserva conservadora, não tráfego medido.','attempts_upper_bound':a,'reserved_bytes_upper_bound':b}
    save(archive/'unobserved.json',note);normal(r)
    s['attempts']+=a;s['reserved_bytes']+=b;s['pending']=None;s['navigation_v3_abandoned']=note;save(STATE,s)
    print('Tentativa sem registro arquivada; debitados até',a,'GETs e',b,'bytes de reserva (limite conservador).',flush=True)


def main():
    global BRIDGE
    parser=argparse.ArgumentParser();parser.add_argument('--recover-missing-b3-d',action='store_true');args=parser.parse_args()
    r,inventory=idle();served()
    assert set(zones().values())=={'hls'} or (STATE.exists() and read(STATE).get('pending')), 'Zona não restaurada.'
    corpus=read(CORPUS);rows={x['path']:x for x in corpus['objects'][:4]}
    assert len(rows)==4 and corpus['max_attempts']==LIMIT_ATTEMPTS and corpus['max_reserved_bytes']==LIMIT_BYTES
    assert STATE.exists(), 'Estado original ausente; não inicia nova campanha.'
    s=read(STATE);assert s.get('campaign')=='W8-plus' and s.get('order')==[list(x) for x in ORDER] and s.get('pilot')==PILOT
    directory=ROOT/'startup-pilots'/s['pilot']
    s=authorize(s,directory,rows,corpus)
    if s['status']!='running':print('Lote encerrado:',s['status'],'|',directory);return
    save(directory/'navigation-v3.json',{'utc':utc(),'executor_sha256':sha(Path(__file__)),'javascript_sha256':sha(CORPUS.with_name('startup-plus.mjs')),'transport':'same-tab navigation; result via fragment then same-origin POST','protocol_revision':3,'visibility_required':True,'limits':{'attempts':LIMIT_ATTEMPTS,'reserved_bytes':LIMIT_BYTES}})
    BRIDGE=Bridge(directory)
    # Check Windows-to-WSL loopback before authorizing any fresh media request.
    try:
        subprocess.run(['powershell.exe','-NoProfile','-Command',f"$ErrorActionPreference='Stop'; (Invoke-WebRequest -UseBasicParsing -TimeoutSec 8 '{BRIDGE.base}').StatusCode"],timeout=20,check=True,capture_output=True)
    except (OSError,subprocess.SubprocessError) as e:
        raise RuntimeError('Ponte local não acessível pelo Windows; nenhuma nova condição foi aberta.') from e
    if s.get('pending') and not find_record(directory,s,s['pending']['trial'],s['pending']['zone']):
        if args.recover_missing_b3_d:abandon_missing_b3d(s,directory,rows,r)
        else:raise RuntimeError('Registro pendente ausente; não reiniciado.')
    launch(BRIDGE.base);BRIDGE.opened=True
    print('Aguardando confirmação da aba, sem iniciar mídia...',flush=True)
    if not BRIDGE.browser_ready.wait(90):raise RuntimeError('Aba não confirmou visibilidade; nenhuma sessão nova aberta.')
    print('Ponte confirmada. Retomada W8: sessões preservadas; orçamento consumido:',s['attempts'],s['reserved_bytes'],flush=True)
    for i in range(s['next'],len(ORDER)):
        b,c=ORDER[i];trial=f'b{b}-{c}';name=f"startup-plus-{s['pilot']}-{trial}"
        if s['pending']:
            p=s['pending'];assert p['trial']==trial,'Condição pendente divergente';zone=p['zone']
            print('Recuperando somente o registro da condição pendente; não reabrindo a sessão.',flush=True)
        else:
            r,_=idle();assert set(zones().values())=={'hls'},'Cache não restaurado'
            # A trial cannot exceed the aggregate cap, even after unknown prior consumption.
            sizes=[x['bytes']+65536 for x in rows.values()]; need=8 if c=='D' else 4; need_bytes=(sum(sizes) if c=='D' else 0)+4*max(sizes)
            if s['attempts']+need>LIMIT_ATTEMPTS or s['reserved_bytes']+need_bytes>LIMIT_BYTES:raise RuntimeError('Saldo insuficiente para autorizar toda a próxima sessão; resultados preservados.')
            zone='hls' if c=='A' else 'off' if c=='B' else 'lab_'+secrets.token_hex(12)+'_1'
            s['pending']={'trial':trial,'zone':zone,'started_epoch':time.time()};save(STATE,s)
            try:
                if zone!='hls':r.apply_cache(zone)
                observed=zones();assert set(observed.values())=={zone}, 'Zona efetiva divergente'
                save(directory/(trial+'-cache.json'),{'zone':zone,'observed':observed,'utc':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime())})
            except Exception:
                normal(r);s['status']='review';save(STATE,s);raise
            url='http://127.0.0.1:8090/static/startup-plus.html?'+urlencode({'pilot':s['pilot'],'trial':trial,'case':c,'zone':zone,'base_attempts':s['attempts'],'base_reserved':s['reserved_bytes']})
            BRIDGE.publish(url,trial,zone)
        print(f'Bloco {b}/8, condição {c}: aguardando registro pela ponte local.',flush=True)
        end=time.monotonic()+180;found=None
        while time.monotonic()<end:
            found=find_record(directory,s,trial,zone)
            if found:break
            time.sleep(1)
        if not found:raise RuntimeError('Registro não encontrado. Exporte na página sem iniciar novamente e execute o mesmo comando para registrar. Não abra outra sessão.')
        path,obj=found;target=directory/(trial+'.json')
        try:good,ledger=valid(obj,s,trial,c,zone,rows,corpus)
        except Exception:
            save(directory/(trial+'-rejected-import.json'),obj)
            normal(r);s['status']='review';save(STATE,s);raise
        save(target,obj)
        normal(r);s['attempts']=ledger['attempts'];s['reserved_bytes']=ledger['reserved_bytes'];s['pending']=None;s['results'].append({'trial':trial,'condition':c,'eligible':good,**obj['metrics']});s['next']=i+1;s['status']='running' if good else 'review';save(STATE,s)
        print(f'{trial}: elegível={good} | {obj["metrics"]} | saldo={LIMIT_ATTEMPTS-s["attempts"]} GETs',flush=True)
        if not good:print('Coleta interrompida. Registro preservado:',target);return
    s['status']='complete';save(STATE,s);save(directory/'summary.json',s)
    BRIDGE.finished=True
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
            finally:
                if BRIDGE:BRIDGE.close()
                export()
    except (Exception,KeyboardInterrupt) as e:raise SystemExit('ERRO: '+str(e))
