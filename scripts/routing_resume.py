#!/usr/bin/env python3
"""Retoma lote R v2 interrompido antes da primeira submissão, sem repetir piloto."""
import argparse
import fcntl
import json
from pathlib import Path
import sys
import time
import routing_batch as b

v = b.v2


def synced(window):
    # A resposta da CLI pode anteceder a publicação do novo estado pelo Runner.
    # Somente espera a publicação: nunca reenvia wan-open nem submit.
    deadline = time.monotonic() + 45
    last = None
    while True:
        p = b.local_ready()
        w = p['wan']
        if w.get('deadline') == window['deadline']:
            for key in ('attempt_limit', 'byte_limit', 'window_seconds'):
                if w.get(key) != window.get(key):
                    raise RuntimeError('Limites da janela divergentes: '+key)
            return w
        last = w.get('deadline')
        if time.monotonic() >= deadline:
            raise RuntimeError(f'Janela aceita não confirmada no Runner: esperado {window["deadline"]}, observado {last}. Não renovar.')
        time.sleep(2)


def fits(w):
    return (w.get('open') and not w.get('sealed')
            and w['attempt_limit']-w['attempts'] >= b.MIN_ATTEMPTS
            and w['byte_limit']-w['bytes'] >= b.MIN_BYTES
            and w['seconds_left'] >= b.MIN_SECONDS)


def check_budget(window):
    w = synced(window)
    if not fits(w):
        raise RuntimeError('Margem insuficiente antes da submissão; nenhuma tentativa enviada.')
    return w


def replacement(old):
    # A janela substituída deve ter consumo zero observado antes e após expirar.
    w = synced(old)
    if w['attempts'] != 0 or w['bytes'] != 0:
        raise RuntimeError('Janela já consumida; não pode ser substituída.')
    b.expire_prior()
    w = synced(old)
    if w['attempts'] != 0 or w['bytes'] != 0 or w['seconds_left'] > 0:
        raise RuntimeError('Janela original não expirou sem consumo.')
    b.save(b.BATCH/'window-1-replacement-intent.json', {'previous':w,'attempts':b.ATTEMPTS,'mib':b.MIB,'seconds':b.SECONDS})
    rec = b.last_json(v.call('wan-open',v.WORK,'--attempts',b.ATTEMPTS,'--mib',b.MIB,'--seconds',b.SECONDS))
    b.save(b.BATCH/'window-1-replacement-receipt.json',rec)
    w = rec['result']
    if not w.get('open') or w.get('sealed') or w['attempts'] != 0 or w['bytes'] != 0 or w['attempt_limit'] != b.ATTEMPTS or w['byte_limit'] != b.MIB*1024**2 or w['window_seconds'] != b.SECONDS:
        raise RuntimeError('Janela substituta diverge dos limites autorizados.')
    return w


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--authorize', action='store_true', help='Reutiliza as 3 cotas autorizadas, podendo substituir a primeira somente se expirada e sem consumo.')
    args=parser.parse_args()
    if not args.authorize: parser.error('Exige --authorize.')
    v.plan()
    pilot=v.read(v.OUT/'pilot-report.json')
    if not pilot.get('eligible') or pilot.get('id')!='55f9527291cf427196137d8e':
        raise RuntimeError('Piloto esperado ausente.')
    if not v.validate_result(pilot['id'],v.read(v.OUT/'scenarios/r-pilot-conflict-v2.json'))['eligible']:
        raise RuntimeError('Revalidação local do piloto falhou.')
    matrix=v.read(v.OUT/'matrix.json')
    if len(matrix)!=18 or len({r['name'] for r in matrix})!=18 or any(sum(r['block']==j for r in matrix)!=6 for j in (1,2,3)):
        raise RuntimeError('Matriz divergente.')
    with (v.OUT/'batch.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        initial=v.read(b.BATCH/'summary.json')
        if initial['planned_rounds']!=18 or initial['reported_rounds']!=0 or initial['eligible_rounds']!=0:
            raise RuntimeError('Este recuperador só aceita o lote sem rodadas submetidas.')
        allowed={'authorization.json','summary.json','window-1-intent.json','window-1-receipt.json'}
        if {p.name for p in b.BATCH.iterdir()}!=allowed:
            raise RuntimeError('Diário local mudou desde o arquivo recebido; não repetir.')
        auth=v.read(b.BATCH/'authorization.json')
        if auth!={'windows':3,'attempts_per_window':b.ATTEMPTS,'mib_per_window':b.MIB,'seconds_per_window':b.SECONDS,'pilot':pilot['id']}:
            raise RuntimeError('Orçamento original divergente.')
        old=v.read(b.BATCH/'window-1-receipt.json')['result']
        if old['attempt_limit']!=b.ATTEMPTS or old['byte_limit']!=b.MIB*1024**2 or old['window_seconds']!=b.SECONDS:
            raise RuntimeError('Janela anterior divergente.')
        # Verificar também o estado autoritativo do lease, sem acesso WAN.
        lease=v.read(v.WORK/'wan/lease.json')
        if lease['deadline']!=old['deadline'] or lease['limits']!={'attempts':b.ATTEMPTS,'mib':b.MIB,'seconds':b.SECONDS}:
            raise RuntimeError('Outra janela foi aberta; não retomar automaticamente.')
        current=synced(old)
        if current['attempts']!=0 or current['bytes']!=0:
            raise RuntimeError('Janela original apresenta consumo não atribuído ao lote.')
        (b.BATCH/'summary.json').rename(b.BATCH/'summary-before-resume.json')
        b.save(b.BATCH/'resume-authorization.json',{'pilot':pilot['id'],'original_window':old,'matrix_order_preserved':True,'unused_replacement_allowed':True})
        b.check_budget=check_budget
        index=0
        try:
            window=old
            if not fits(current):
                b.say('Primeira janela sem consumo e sem margem suficiente; substituir somente após expirar.')
                window=replacement(old)
            for slot in (1,2,3):
                if slot>1:
                    window=b.open_window(slot)
                w=synced(window)
                b.say(f'Janela {slot}: {w["seconds_left"]:.0f}s, {w["attempts"]} consultas consumidas.')
                while index<len(matrix):
                    w=synced(window)
                    if not fits(w):
                        b.say('Margem insuficiente; preservar rodadas e passar à próxima janela autorizada.')
                        break
                    row=matrix[index]
                    b.save(b.BATCH/(row['name']+'-window.json'),{'slot':slot,'deadline':window['deadline']})
                    b.execute(row,window,index+1)
                    index+=1
                if index==len(matrix): break
            if index==len(matrix):
                b.say('Campanha concluída: 18 rodadas elegíveis.')
            else:
                b.say(f'Orçamento encerrado: {index}/18 rodadas elegíveis. Não abrir janela adicional.')
        except (Exception,KeyboardInterrupt) as exc:
            b.say('COLETA INTERROMPIDA:',repr(exc))
            b.save(b.BATCH/'resume-stop.json',{'reason':repr(exc),'eligible_completed':index})
            b.archive()
            return 2
        b.archive()
        return 0 if index==18 else 2


if __name__=='__main__':
    try: sys.exit(main())
    except (OSError,ValueError,KeyError,RuntimeError) as exc: sys.exit('ERRO: '+str(exc))
