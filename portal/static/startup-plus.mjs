import {observedLoader, validateTarget} from './network.mjs';
const $=id=>document.getElementById(id);
const video=$('video'), params=new URLSearchParams(location.search);
const pilot=params.get('pilot'), condition=params.get('case'), zone=params.get('zone');
const trial=params.get('trial'), baseAttempts=Number(params.get('base_attempts')), baseReserved=Number(params.get('base_reserved'));
const bridge=params.get('bridge');
const key='minicdn-startup-plus:'+pilot+':'+trial+(params.get('retry')==='1'?':'+zone:'');
const lockKey='minicdn-startup-plus:'+pilot;
const retryA=false;
let corpus, source, result, running=false, done=false, hls, timer, deadline, frameHandle, started, firstPlaying, firstFrame, positionAtStart, stoppedAt, failure;
let demandCount=0;
const pending=[], completed=new Set(), inflight=new Set();
const display=msg=>{$('out').textContent=msg;};
const utc=()=>new Date().toISOString();
const loadLedger=()=>JSON.parse(localStorage.getItem(key)||JSON.stringify({attempts:baseAttempts,reserved_bytes:baseReserved,cases:{}}));
const saveLedger=x=>localStorage.setItem(key,JSON.stringify(x));
const digest=async bytes=>Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes)),v=>v.toString(16).padStart(2,'0')).join('');
const media=()=>new Map(corpus.objects.map(o=>[o.path,o]));
const headers=()=>condition==='A'?{}:{Accept:'application/vnd.minicdn.live-experimental'};
function reserve(path,phase){
  const obj=media().get(path); if(!obj)throw Error('Objeto fora do recorte autorizado: '+path);
  if(phase==='demand'&&++demandCount>corpus.max_case_demand_attempts)throw Error('Teto de GETs da sessão');
  const l=loadLedger(), reserved=obj.bytes+65536;
  if(l.attempts>=corpus.max_attempts||l.reserved_bytes+reserved>corpus.max_reserved_bytes)throw Error('Teto agregado do piloto');
  l.attempts++;l.reserved_bytes+=reserved;saveLedger(l);
  const row={phase,path,utc:utc(),reserved_bytes:reserved,status:null,bytes:0,cache:null,request_id:null,sha256:null,error:null};
  result.admissions.push(row);return [obj,row];
}
async function readObject(raw,phase,signal,hook={}){
  const marker={};inflight.add(marker);try{return await readObjectInner(raw,phase,signal,hook);}finally{inflight.delete(marker);}
}
async function readObjectInner(raw,phase,signal,hook={}){
  const url=validateTarget(raw,source.url,{id:corpus.media_id,version:corpus.version});
  const [obj,row]=reserve(url.pathname,phase);let response,reader;
  try{
    response=await fetch(url,{mode:'cors',credentials:'omit',redirect:'error',cache:'no-store',headers:headers(),signal});
    row.status=response.status;row.cache=response.headers.get('X-Cache-Status');row.request_id=response.headers.get('X-Request-ID');hook.headers?.(response);
    if(response.status!==200)throw Error('HTTP '+response.status);
    if(condition!=='A'){
      if(response.headers.get('X-MiniCDN-Browser-Cache')!=='experimental-v1'||!/(^|,)\s*no-store\s*(,|$)/i.test(response.headers.get('Cache-Control')||''))throw Error('Modo experimental não confirmado');
      const expected=condition==='B'?'DISABLED':phase==='warm'?'MISS':condition==='D'?'HIT':completed.has(url.pathname)?'HIT':'MISS';
      if(row.cache!==expected)throw Error('Cache esperado '+expected+', observado '+row.cache);
    }
    const length=response.headers.get('Content-Length');
    if(length!==null&&!response.headers.get('Content-Encoding')&&Number(length)>obj.bytes)throw Error('Content-Length excede corpus');
    reader=response.body.getReader();const out=new Uint8Array(obj.bytes);
    while(true){const {done,value}=await reader.read();if(done)break;if(row.bytes+value.byteLength>obj.bytes)throw Error('Corpo excede tamanho autorizado');out.set(value,row.bytes);row.bytes+=value.byteLength;hook.chunk?.(value);}
    if(row.bytes!==obj.bytes)throw Error('Tamanho divergente');
    completed.add(url.pathname);
    const hash=digest(out).then(v=>{row.sha256=v;if(v!==obj.sha256)row.error='SHA-256 divergente';}).catch(e=>{row.error=String(e)});pending.push(hash);
    if(phase==='warm'){await hash;if(row.error)throw Error(row.error);}
    return out;
  }catch(e){row.error=String(e);try{if(reader)await reader.cancel();else await response?.body?.cancel();}catch{}throw e;}
  finally{try{reader?.releaseLock();}catch{}}
}
function stop(reason){if(done||!running)return;done=true;failure=reason;stoppedAt=performance.now();result.end_position_s=video.currentTime;clearTimeout(timer);clearTimeout(deadline);if(frameHandle!==undefined)video.cancelVideoFrameCallback(frameHandle);if(hls)hls.destroy();video.pause();video.removeAttribute('src');video.load();}
$('stop').onclick=()=>stop('encerramento manual');
$('save').onclick=()=>{if(!result)return;const u=URL.createObjectURL(new Blob([JSON.stringify(result,null,2)],{type:'application/json'}));const a=document.createElement('a');a.href=u;a.download='startup-plus-'+pilot+'-'+trial+'.json';a.click();setTimeout(()=>URL.revokeObjectURL(u),1000);};
function bridgeTarget(){const u=new URL(bridge);if(u.origin!=='http://127.0.0.1:18781'||!/^\/[a-f0-9]{32}\/$/.test(u.pathname)||params.get('transport')!=='navigation-v3')throw Error('Ponte local inválida');return u;}
function sendRecord(){const u=bridgeTarget();u.hash='record='+encodeURIComponent(JSON.stringify(result));location.replace(u.href);}
async function main(){
  if(!/^[a-f0-9]{24}$/.test(pilot||'')||!['A','B','C','D'].includes(condition)||!zone||!/^b[3-8]-[ABCD]$/.test(trial||'')||!Number.isInteger(baseAttempts)||baseAttempts<0||!Number.isInteger(baseReserved)||baseReserved<0)throw Error('Abra o endereço emitido pelo script local');
  [corpus,source]=await Promise.all([fetch('/static/startup-plus-corpus.json',{cache:'no-store'}).then(r=>{if(!r.ok)throw Error('Corpus indisponível');return r.json()}),fetch('/config.json',{cache:'no-store'}).then(r=>r.json()).then(c=>{if(c.environment!=='wan')throw Error('Ambiente não WAN');return c.sources.find(s=>s.id===(condition==='A'?'origin':'edge-02'))})]);
  corpus.objects=corpus.objects.slice(0,4);corpus.max_case_demand_attempts=4;
  if(!source||!globalThis.Hls?.isSupported()||!video.requestVideoFrameCallback||!navigator.locks||!crypto.subtle)throw Error('Navegador ou configuração incompatível');
  if(condition==='A'&&!source.url.startsWith('https://')||condition!=='A'&&source.url!=='http://127.0.0.1:47182')throw Error('Fonte fora do protocolo');
  $('info').textContent='Condição '+condition+' | '+source.label+' | zona '+zone+' | '+corpus.objects.length+' objetos permitidos';
  if(!bridge)throw Error('Use o executor de retomada W8.');
  bridgeTarget();
  $('go').disabled=false;
  $('go').onclick=async()=>{
    $('go').disabled=true;
    try{bridgeTarget();await navigator.locks.request(lockKey,{ifAvailable:true},async lock=>{
      if(!lock)throw Error('Outra condição está ativa');const l=loadLedger();if(document.visibilityState!=='visible')throw Error('Mantenha a página visível');
      if(l.cases[condition]||l.attempts!==baseAttempts||l.reserved_bytes!==baseReserved)throw Error('Condição já iniciada ou orçamento divergente. Não repita.');
      l.cases[condition]='started';saveLedger(l);result={schema_version:1,protocol_revision:3,trial,pilot,condition,zone,source_id:source.id,media_id:corpus.media_id,version:corpus.version,playlist:corpus.playlist,started_utc:utc(),hls_version:Hls.version,admissions:[],requests:[],events:[]};
      running=true;$('stop').disabled=false;display('Executando condição '+condition);
      document.addEventListener('visibilitychange',()=>{if(!done&&running&&document.visibilityState!=='visible'){result.events.push({type:'hidden',t_ms:started===undefined?null:performance.now()-started,position_s:video.currentTime});stop('Página deixou de estar visível');}});
      const maybeFinish=()=>{if(!done&&firstPlaying!==undefined&&firstFrame!==undefined)stop(null);};
      try{
        if(condition==='D'){
          display('Preparação de D (fora do relógio de startup)…');
          for(const obj of corpus.objects){if(done)throw Error('Preparação interrompida');await readObject(source.url+obj.path,'warm',AbortSignal.timeout(15000));}
          await new Promise(r=>setTimeout(r,1000));
        }
        if(done)throw Error('Sessão interrompida');
        const Base=observedLoader(source.url,{id:corpus.media_id,version:corpus.version},row=>result.requests.push(row),condition==='A'?'origin-no-store':'edge-experimental-v1',condition==='A'?null:'live');
        class Loader extends Base{async read(context){this.url=validateTarget(context.url,source.url,{id:corpus.media_id,version:corpus.version});if(context.rangeEnd||context.rangeStart||context.headers&&Object.keys(context.headers).length)throw Error('Range/cabeçalho inesperado');this.bodyReads=0;const bytes=await readObject(this.url.href,'demand',this.controller.signal,{headers:r=>{this.response=r;this.headersReceived=performance.now();},chunk:v=>{if(this.firstByte==null){this.firstByte=performance.now();this.stats.loading.first=this.headersReceived;}this.stats.loaded+=v.byteLength;this.bodyReads++;}});this.bodyFinished=performance.now();this.stats.total=this.stats.loaded;return context.responseType==='arraybuffer'?bytes.buffer:new TextDecoder().decode(bytes);}}
        const retry=Object.fromEntries(['manifestLoadPolicy','playlistLoadPolicy','fragLoadPolicy'].map(k=>{const d=Hls.DefaultConfig[k].default;const zero=x=>x?{...x,maxNumRetry:0}:x;return [k,{default:{...d,errorRetry:zero(d.errorRetry),timeoutRetry:zero(d.timeoutRetry)}}]}));
        hls=new Hls({...retry,loader:Loader,enableWorker:false,progressive:false,lowLatencyMode:false,maxBufferLength:6,maxMaxBufferLength:10,backBufferLength:20,startFragPrefetch:false,startLevel:0,startPosition:0});
        video.addEventListener('playing',()=>{if(firstPlaying===undefined&&!done){firstPlaying=performance.now();positionAtStart=video.currentTime;maybeFinish();}});
        for(const type of ['waiting','stalled','seeking','seeked','error'])video.addEventListener(type,()=>result.events.push({type,t_ms:started===undefined?null:performance.now()-started,position_s:video.currentTime}));
        function onFrame(now,meta){
          if(done)return;
          if(firstFrame===undefined){firstFrame=now;result.first_frame_dimensions=[meta.width,meta.height];}
          maybeFinish();if(done)return;
          frameHandle=video.requestVideoFrameCallback(onFrame);
        }
        frameHandle=video.requestVideoFrameCallback(onFrame);
        hls.on(Hls.Events.ERROR,(_,d)=>{result.events.push({type:'hls_error',detail:d.details,fatal:!!d.fatal});if(d.fatal)stop(d.details||'erro HLS');});
        hls.on(Hls.Events.MANIFEST_PARSED,()=>video.play().catch(e=>stop(String(e))));
        hls.attachMedia(video);started=performance.now();hls.loadSource(source.url+corpus.playlist);deadline=setTimeout(()=>stop('timeout global de 30 s'),30000);
        while(!done)await new Promise(r=>setTimeout(r,100));
      }catch(e){stop(String(e));}
      const settleDeadline=performance.now()+3000;while(inflight.size&&performance.now()<settleDeadline)await new Promise(r=>setTimeout(r,30));await Promise.allSettled(pending);await new Promise(r=>setTimeout(r,200));
      const successful=result.admissions.filter(x=>x.phase==='demand'&&x.status===200&&!x.error&&x.sha256);
      const matches=successful.every(x=>result.requests.some(r=>r.path===x.path&&r.bytes===x.bytes&&r.status===200&&r.transport==='network'));
      const demandErrors=result.admissions.filter(x=>x.phase==='demand'&&x.error&&!/AbortError/.test(x.error));
      const progress=(result.end_position_s??0)-(positionAtStart??0);
      result.metrics={startup_ms:started!==undefined&&firstPlaying!==undefined?firstPlaying-started:null,first_frame_ms:started!==undefined&&firstFrame!==undefined?firstFrame-started:null,position_advance_s:progress,elapsed_after_playing_ms:firstPlaying!==undefined?stoppedAt-firstPlaying:null};
      result.eligible=!failure&&!inflight.size&&firstPlaying!==undefined&&firstFrame!==undefined&&successful.some(x=>x.path.endsWith('/segment00000.ts'))&&successful.some(x=>x.path===corpus.playlist)&&matches&&!demandErrors.length&&result.first_frame_dimensions?.join('x')==='1280x640'&&result.admissions.filter(x=>x.phase==='warm').every(x=>!x.error&&x.cache==='MISS'&&x.sha256);
      result.reason=failure||(!result.eligible?'Verificar primeiro quadro, erros, hashes e confirmação de rede':null);result.ended_utc=utc();const ledger=loadLedger();ledger.cases[condition]=result.eligible?'eligible':'review';saveLedger(ledger);result.ledger=ledger;
      display(JSON.stringify({eligible:result.eligible,reason:result.reason,metrics:result.metrics,attempts:ledger.attempts,reserved_MiB:ledger.reserved_bytes/1048576},null,2));$('save').disabled=false;$('stop').disabled=true;running=false;if(!bridge)$('save').click();
    });
    if(bridge&&result?.ended_utc){try{localStorage.setItem(key+':record',JSON.stringify(result));sendRecord();}catch(e){display($('out').textContent+'\nFalha na ponte; exporte o JSON sem repetir a sessão: '+String(e));$('save').click();}}
    }catch(e){display(String(e));}
  };
  const launch=()=>{if(document.visibilityState==='visible'&&!$('go').disabled)setTimeout(()=>{if(document.visibilityState==='visible'&&!$('go').disabled)$('go').click();},500);};
  document.addEventListener('visibilitychange',launch);launch();
}
main().catch(e=>display(String(e)));
