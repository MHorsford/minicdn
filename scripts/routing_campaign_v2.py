#!/usr/bin/env python3
"""Campanha R isolada: usa o contrato e o Runner existentes, sem modificar o sistema."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
WORK = Path(os.environ.get('MINICDN_WORKSPACE', str(Path.home()/'.local/state/minicdn/platform-wan')))
OUT = WORK/'routing-campaign-v2'
ASSET = {'media_id':'98a8e1bd17584de59f6d04570911f65f','version':'b437a4545aa74185a6589113ec8f3848','profile':'360p'}
POLICIES = ('round-robin','least-latency','adaptive')


def read(p):
    return json.loads(p.read_text())


def write(p, d):
    p.parent.mkdir(parents=True, exist_ok=True)
    if p.exists():
        if read(p) != d:
            raise RuntimeError(f'Plano existente diverge: {p}')
        return
    p.write_text(json.dumps(d, ensure_ascii=False, indent=2)+'\n')


def scenario(name, block, slow, conflict, policy):
    fast = 'edge-02' if slow == 'edge-01' else 'edge-01'
    def group(gid, n, dest, offset, interval, pol):
        return dict(id=gid, clients=n, destination=dest, workload='burst', policy=pol,
                    arrival='simultaneous', offset_s=offset, interval_s=interval,
                    duration_s=24, max_requests=4, assets=[ASSET], loop=False)
    groups = [group('dir-a', 2, fast, 0, 18, 'round-robin'),
              group('dir-b', 2, fast if conflict else slow, 0, 18, 'round-robin'),
              group('auto', 4, 'automatic', 12, 6, policy)]
    net = dict(schema_version=1, link='client-'+slow, direction='both',
               delay_ms=5 if conflict else 25, jitter_ms=0, distribution='uniform',
               loss_pct=0, rate_mbps=None, queue_packets=1000, duration_s=45, offset_s=0, seed=None)
    return dict(schema_version=2, environment='wan', condition='R', mode='scientific',
                repetitions=1, browser=False, network_plan=[net],
                load=dict(schema_version=1, name=name, seed=91200+block, retries=0,
                          timeout_s=4, global_limits=dict(clients=8, connections=4,rps=10,mib=12,duration_s=45), groups=groups))


def plan():
    sys.path.insert(0, str(ROOT/'portal'))
    from lab.contract import scenario as validate
    matrix=[]
    for b in range(1,4):
        for s in (1,2):
            slow = 'edge-01' if (b+s)%2==0 else 'edge-02'
            for p in POLICIES[b-1:]+POLICIES[:b-1]:
                name=f'r-s{s}-b{b}-{p}'
                spec=scenario(name,b,slow,s==2,p)
                validate(spec)
                write(OUT/'scenarios'/(name+'.json'),spec)
                matrix.append(dict(name=name, scenario=s, block=b, policy=p, slow=slow))
    pilot=scenario('r-pilot-conflict-v2',0,'edge-02',True,'adaptive')
    validate(pilot)
    write(OUT/'scenarios'/'r-pilot-conflict-v2.json',pilot)
    write(OUT/'matrix.json',matrix)
    print('Plano local validado: 18 rodadas + 1 piloto. Nenhuma consulta WAN feita pelo planejamento.',flush=True)
    print('Plano:',OUT,flush=True)


def platform():
    p=read(WORK/'public/platform.json')
    if not p.get('online') or time.time()-p.get('heartbeat',0)>15 or p.get('active'):
        raise RuntimeError('Runner deve estar online e ocioso.')
    if p.get('environment')!='wan' or p.get('wan_experiment'):
        raise RuntimeError('Esperado perfil WAN normal, não uma execução em andamento.')
    n=p.get('netem',{})
    if not n.get('available') or not n.get('baseline_verified'):
        raise RuntimeError('NetEm indisponível ou baseline não verificada.')
    req=Request('http://127.0.0.1:8090/api/edges',headers={'X-MiniCDN-Control':'1'})
    with urlopen(req,timeout=5) as response:
        view=json.load(response)
    if len(view.get('edges',[]))!=2 or any(sum(e['sessions'].values()) or e['delivery']['state']!='up' or e['process']['state']!='up' for e in view['edges']):
        raise RuntimeError('Os dois Edges devem estar disponíveis e sem sessões.')
    generator=p["inventory"]["services"]["generator"]["id"]
    check=subprocess.run(["docker","exec",generator,"python","-c",
        "import inspect; from loadgen.engine import Run; from loadgen.http import Transport; "
        "assert 'routing_wan_frozen_v2' in inspect.getsource(Run); "
        "assert 'routing_require_hit' in inspect.getsource(Transport); print('Correção carregada no gerador')"],
        text=True,capture_output=True,timeout=15)
    if check.returncode:
        raise RuntimeError('Imagem do gerador sem a correção: '+check.stderr)
    print(check.stdout.strip(),flush=True)
    return p


def call(*args):
    cmd=[sys.executable, str(ROOT/'scripts/experiment.py'), *map(str,args)]
    return subprocess.run(cmd,cwd=ROOT,text=True,capture_output=True)


def validate_result(run, spec):
    r=WORK/'public/runs'/run
    state=read(r/'state.json')
    report={'id':run,'state':state.get('state'),'reason':state.get('reason'),'eligible':False}
    if state.get('state')!='completed':
        return report
    part=r/'r1'; rt=read(part/'routing.json'); a=read(part/'attribution.json'); summary=read(part/'summary.json')
    before=read(part/'wan-demand-start.json'); after=read(part/'wan.json')
    w=read(part/'warm.json')
    policy=spec['load']['groups'][-1]['policy']; slow=spec['network_plan'][0]['link'].removeprefix('client-'); fast='edge-02' if slow=='edge-01' else 'edge-01'
    auto=[d for d in rt['decisions'] if d.get('policy')==policy and d.get('previous_edge') is None]
    manual=[d for d in rt['decisions'] if d.get('policy')=='manual' and d.get('previous_edge') is None]
    rows=[]
    for d in auto:
        raw=d.get('raw',{}); f=raw.get(fast,{}); s=raw.get(slow,{})
        rows.append({'edge':d.get('edge_id'),'eligible':d.get('eligible'),'fast_ms':f.get('latency_ms'),'slow_ms':s.get('latency_ms'),'fast_sessions':f.get('sessions'),'slow_sessions':s.get('sessions'),'scores':d.get('scores'),'reason':d.get('reason')})
    first=rows[0] if rows else {}; conflict=spec['network_plan'][0]['delay_ms']==5
    checks={'cache_restored':state.get('cache_restored') is True,'network_restored':state.get('network_restored') is True,
        'warm_verified':len(w)==16 and all(x.get('status')==200 and x.get('cache')==('MISS' if x['phase']=='warm' else 'HIT') for x in w),
        'demand_hit':a.get('cache_observed_expected') is True and summary.get('request_hit_percent')==100,
        'netem_verified':a.get('network_verified') is True and a.get('network_steady_for_demand') is True,
        'wan_unchanged':before.get('attempts')==after.get('attempts') and before.get('bytes')==after.get('bytes'),
        'trace_complete':summary.get('planned_unique')==32 and summary.get('successful_attempts')==32 and summary.get('failed_attempts')==0 and summary.get('cancelled_attempts')==0,
        'decisions':len(auto)==4 and len(manual)==4 and len({d['session_id'] for d in auto+manual})==8,
        'both_eligible':len(rows)==4 and all(set(x.get('eligible') or [])=={'edge-01','edge-02'} for x in rows),
        'latency_observed':len(rows)==4 and all(x['fast_ms'] is not None and x['slow_ms'] is not None and x['slow_ms']>x['fast_ms'] for x in rows),
        'initial_load_observed':first.get('fast_sessions')==(4 if conflict else 2) and first.get('slow_sessions')==(0 if conflict else 2)}
    requests=read(part/'requests.json')
    preflight=[x for x in requests if x.get('phase')=='preflight']
    demand=[x for x in requests if x.get('phase')=='demand']
    models=read(part/'corpus.json')
    checks['local_preflight']=bool(preflight) and all(
        x.get('destination') in ('edge-01','edge-02') and x.get('status')==200
        and x.get('cache_status')=='HIT' and x.get('observed_edge')==x.get('destination')
        and not x.get('error') for x in preflight)
    checks['corpus_integrity']=len(demand)==32 and all(
        x.get('path') in models and x.get('sha256')==models[x['path']]['sha256']
        and x.get('bytes')==models[x['path']]['bytes'] for x in demand)
    report.update(checks=checks, decisions=rows, eligible=all(checks.values()), wan_end=after)
    return report


def pilot():
    plan(); p=platform(); existing=OUT/'pilot-receipt.json'
    if existing.exists():
        raise RuntimeError('Piloto já submetido. Não repetir automaticamente: '+str(existing))
    if p['wan'].get('open') or p['wan'].get('seconds_left',0)>0:
        raise RuntimeError('Janela anterior ainda vigente. Não será renovada nem usada automaticamente.')
    auth=call('wan-open', WORK, '--attempts',48,'--mib',24,'--seconds',240)
    print(auth.stdout,flush=True)
    if auth.returncode: raise RuntimeError(auth.stderr or 'Não foi possível autorizar a janela.')
    spec_path=OUT/'scenarios/r-pilot-conflict-v2.json'
    print('Executando piloto R — cenário de conflito. Acompanhe o terminal; não abra streaming.',flush=True)
    # O recibo é gravado antes da espera; sem retry mesmo que a coleta seja interrompida.
    sub=call('submit',WORK,spec_path)
    if sub.returncode: raise RuntimeError(sub.stderr or sub.stdout)
    receipt=json.loads(sub.stdout.strip().splitlines()[-1]); write(existing,receipt)
    run=receipt['result']['id']; print('Run:',run,flush=True)
    start=time.monotonic()
    while time.monotonic()-start<900:
        state=read(WORK/'public/runs'/run/'state.json') if (WORK/'public/runs'/run/'state.json').exists() else {}
        if state.get('state') in ('completed','failed','cancelled'): break
        print('Estado:',state.get('state','submitted'),'| preparação:',state.get('preparation'),flush=True)
        time.sleep(10)
    else: raise RuntimeError('Prazo local excedido. Não submeter outra execução; verificar run '+run)
    report=validate_result(run,read(spec_path))
    write(OUT/'pilot-report.json',report)
    print(json.dumps(report,ensure_ascii=False,indent=2),flush=True)
    print('Relatório:',OUT/'pilot-report.json',flush=True)
    if not report['eligible']: sys.exit(2)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('action',choices=['plan','pilot'])
    parser.add_argument('--authorize',action='store_true',help='Autoriza uma janela de 48 tentativas/24 MiB/240 s para o piloto.')
    args=parser.parse_args()
    try:
        if args.action=='plan': plan()
        elif not args.authorize: parser.error('O piloto exige --authorize para a nova janela WAN.')
        else: pilot()
    except (OSError,ValueError,KeyError,RuntimeError) as exc:
        sys.exit('ERRO: '+str(exc))
