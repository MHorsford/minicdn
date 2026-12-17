#!/usr/bin/env python3
"""Executa a matriz R v2 congelada; nenhuma mudança no Runner/Controller."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import sys
import tarfile
import time

import routing_campaign_v2 as v2

BATCH = v2.OUT / 'batch'
ATTEMPTS, MIB, SECONDS = 120, 24, 1350
# Margens conservadoras a partir do piloto: 15 tentativas, 2.45 MiB, ~165 s.
MIN_ATTEMPTS, MIN_BYTES, MIN_SECONDS = 18, 4 * 1024**2, 240
ID = re.compile(r'[a-f0-9]{24}')
TERMINAL = {'completed', 'failed', 'cancelled'}


def say(*args):
    print(*args, flush=True)


def save(path, data):
    # Nunca sobrescreve evidências de admissão ou submissão.
    v2.write(path, data)


def last_json(result):
    if result.returncode:
        raise RuntimeError(result.stderr or result.stdout or 'Comando do Runner falhou.')
    data = json.loads(result.stdout.strip().splitlines()[-1])
    if data.get('status') != 'accepted':
        raise RuntimeError('Runner recusou: '+json.dumps(data, ensure_ascii=False))
    return data


def local_ready():
    # Somente verificações locais, sem reabrir janelas nem executar mídia.
    deadline = time.monotonic() + 45
    while True:
        try:
            p = v2.platform()
            if p['wan'].get('sealed'):
                raise RuntimeError('Gateway ainda selado.')
            return p
        except (OSError, ValueError, RuntimeError, KeyError) as exc:
            if time.monotonic() >= deadline:
                raise RuntimeError('Plataforma não voltou ao estado normal: '+str(exc)) from exc
            time.sleep(3)


def expire_prior():
    p = local_ready()
    remaining = float(p['wan'].get('seconds_left', 0))
    if remaining > 1500:
        raise RuntimeError('Janela anterior fora do limite esperado. Verifique manualmente.')
    if remaining > 0:
        say(f'Janela WAN anterior ainda vigente ({remaining:.0f}s). Sem renovação antecipada.')
        while remaining > 0:
            time.sleep(min(30, remaining + 1))
            p = v2.read(v2.WORK/'public/platform.json')
            if not p.get('online') or time.time()-p.get('heartbeat',0)>15 or p.get('active'):
                raise RuntimeError('Plataforma deixou de estar online e ociosa durante a espera.')
            remaining = float(p['wan'].get('seconds_left',0))
            if remaining > 0:
                say(f'Janela anterior: {remaining:.0f}s restantes.')
        p = local_ready()
    if p['wan'].get('open') or p['wan'].get('seconds_left',0)>0:
        raise RuntimeError('Janela anterior não expirou.')


def open_window(block):
    expire_prior()
    save(BATCH/f'window-{block}-intent.json', {'block':block,'attempts':ATTEMPTS,'mib':MIB,'seconds':SECONDS})
    receipt = last_json(v2.call('wan-open', v2.WORK, '--attempts', ATTEMPTS, '--mib', MIB, '--seconds', SECONDS))
    save(BATCH/f'window-{block}-receipt.json', receipt)
    w = receipt['result']
    if not w.get('open') or w.get('sealed') or w.get('attempt_limit') != ATTEMPTS or w.get('byte_limit') != MIB*1024**2 or w.get('window_seconds') != SECONDS:
        raise RuntimeError('Janela retornada diverge do orçamento autorizado.')
    say(f'Bloco {block}: janela aberta, máximo {ATTEMPTS} tentativas / {MIB} MiB / {SECONDS}s.')
    return w


def check_budget(window):
    p = local_ready()
    w = p['wan']
    if w['deadline'] != window['deadline'] or not w['open'] or w.get('sealed'):
        raise RuntimeError('Janela WAN alterada, esgotada ou selada; não submeter rodada.')
    if (w['attempt_limit']-w['attempts'] < MIN_ATTEMPTS
        or w['byte_limit']-w['bytes'] < MIN_BYTES
        or w['seconds_left'] < MIN_SECONDS):
        raise RuntimeError('Margem WAN insuficiente para a próxima rodada; nenhuma nova janela será aberta automaticamente.')
    return w


def wait_run(run):
    end = time.monotonic()+900
    path = v2.WORK/'public/runs'/run/'state.json'
    while time.monotonic() < end:
        if path.exists():
            st = v2.read(path)
            if st.get('state') in TERMINAL:
                return st
            say(' ', run, '|', st.get('state'), '|', st.get('preparation'))
        else:
            say(' ', run, '| aguardando registro do Runner')
        time.sleep(5)
    raise RuntimeError('Prazo local excedido. Não repetir; verificar a rodada '+run)


def execute(row, window, n):
    name = row['name']
    spec_path = v2.OUT/'scenarios'/(name+'.json')
    spec = v2.read(spec_path)
    budget = check_budget(window)
    say(f'[{n}/18] {name} | WAN anterior: {budget["attempts"]} tentativas, {budget["bytes"]/1024**2:.2f} MiB')
    # Intento escrito antes de enviar; falha de transporte nunca causa reenvio.
    save(BATCH/(name+'-intent.json'), {'row':row,'wan_before':budget})
    rec = last_json(v2.call('submit', v2.WORK, spec_path))
    run = rec['result']['id']
    save(BATCH/(name+'-receipt.json'), rec)
    if not ID.fullmatch(run):
        raise RuntimeError('Identificador inesperado no recibo.')
    say('Run:', run)
    wait_run(run)
    report = v2.validate_result(run, spec)
    save(BATCH/(name+'-report.json'), report)
    say(json.dumps({'name':name,'id':run,'eligible':report['eligible'],'checks':report.get('checks'),'decisions':report.get('decisions'),'reason':report.get('reason')}, ensure_ascii=False))
    if not report['eligible']:
        raise RuntimeError('Rodada não elegível; coleta interrompida sem substituição: '+run)
    return report


def archive():
    # Inclui tanto rodadas válidas quanto tentativas rejeitadas; sem fabricar resultados.
    reports = []
    runs = set()
    pilot = v2.read(v2.OUT/'pilot-report.json')
    runs.add(pilot['id'])
    for p in sorted(BATCH.glob('r-*-receipt.json')):
        r = v2.read(p)['result']['id']
        if ID.fullmatch(r): runs.add(r)
    for p in sorted(BATCH.glob('r-*-report.json')):
        reports.append({'name':p.name.removesuffix('-report.json'), **v2.read(p)})
    rows = []
    for sc in (1,2):
        for pol in v2.POLICIES:
            selected = [r for r in reports if r['name'].startswith(f'r-s{sc}-') and r['name'].endswith('-'+pol) and r['eligible']]
            fast = sum(1 for r in selected for d in r['decisions'] if d['edge'] == ('edge-02' if v2.read(v2.OUT/'scenarios'/(r['name']+'.json'))['network_plan'][0]['link']=='client-edge-01' else 'edge-01'))
            total = sum(len(r['decisions']) for r in selected)
            rows.append({'scenario':sc,'policy':pol,'eligible_rounds':len(selected),'fast_assignments':fast,'slow_assignments':total-fast,'total_assignments':total})
    summary={'planned_rounds':18,'reported_rounds':len(reports),'eligible_rounds':sum(r['eligible'] for r in reports),'pilot_excluded':pilot['id'],'rows':rows}
    save(BATCH/'summary.json',summary)
    path=Path.home()/'routing_resultados.tar.gz'
    if path.exists():
        path=Path.home()/f'routing_resultados-{time.time_ns()}.tar.gz'
    with tarfile.open(path,'x:gz') as tf:
        tf.add(v2.OUT, arcname='routing-campaign-v2')
        for run in sorted(runs):
            src = v2.WORK/'public/runs'/run
            if src.is_dir(): tf.add(src, arcname='runs/'+run)
    say(json.dumps(summary,ensure_ascii=False,indent=2))
    say('Arquivo de evidências:',path)
    return path


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--authorize',action='store_true',help='Autoriza até 3 janelas: 120 tentativas, 24 MiB e 1350 s cada; total máximo 360 tentativas/72 MiB.')
    args=parser.parse_args()
    if not args.authorize: parser.error('Exige --authorize para as três janelas WAN.')
    v2.plan()
    pilot=v2.read(v2.OUT/'pilot-report.json')
    if not pilot.get('eligible') or pilot.get('id')!='55f9527291cf427196137d8e':
        raise RuntimeError('Piloto v2 aprovado esperado não encontrado.')
    if not v2.validate_result(pilot['id'],v2.read(v2.OUT/'scenarios/r-pilot-conflict-v2.json'))['eligible']:
        raise RuntimeError('Revalidação local do piloto falhou.')
    matrix=v2.read(v2.OUT/'matrix.json')
    if len(matrix)!=18 or len({r['name'] for r in matrix})!=18 or any(sum(r['block']==b for r in matrix)!=6 for b in (1,2,3)):
        raise RuntimeError('Matriz congelada inválida.')
    # Bloqueio simultâneo e diário de admissão; nunca renova automaticamente uma campanha interrompida.
    with (v2.OUT/'batch.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        BATCH.mkdir(exist_ok=False)
        save(BATCH/'authorization.json',{'windows':3,'attempts_per_window':ATTEMPTS,'mib_per_window':MIB,'seconds_per_window':SECONDS,'pilot':pilot['id']})
        try:
            for block in (1,2,3):
                window=open_window(block)
                for n,row in enumerate(matrix,1):
                    if row['block']==block: execute(row,window,n)
            say('Campanha concluída; 18 rodadas elegíveis.')
        except (Exception,KeyboardInterrupt) as exc:
            say('COLETA INTERROMPIDA:',str(exc) or type(exc).__name__)
            say('Não execute novamente. Nenhuma rodada será substituída automaticamente.')
            archive()
            return 2
        archive()
        return 0


if __name__=='__main__':
    try: sys.exit(main())
    except (OSError,ValueError,KeyError,RuntimeError) as exc:
        sys.exit('ERRO: '+str(exc))
