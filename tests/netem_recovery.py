"""Ensaia rollback com qdiscs reais. Os sinais têm como alvo somente os processos filhos criados aqui."""
import json
from pathlib import Path
import signal
import subprocess
import sys
import time
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts/netem"))
from lab import Lab, docker, lock, read_profile, write

work, output = map(Path,sys.argv[1:])
output.mkdir()
lab = Lab(work)
guard = work/"lock"
cli = [sys.executable, "scripts/netem/lab.py", str(work)]
seedless = Path("scenarios/network/delay-25-both.json")
profile = read_profile(seedless)
results = {}


def cli_call(*args):
    return subprocess.run([*cli,*map(str,args)],capture_output=True,text=True,timeout=70)


def available(app, file):
    until = time.monotonic()+55
    while time.monotonic()<until:
        if file.stat().st_size:
            return
        if app.poll() is not None:
            raise RuntimeError(f"Apply terminou antes da prontidão: {app.returncode}")
        time.sleep(.15)
    raise TimeoutError("Apply sem prontidão.")


def interruption(signum):
    name = signal.Signals(signum).name
    out = output/f"{name}.json"
    with out.open("w") as f, (output/f"{name}.err").open("w") as err:
        app = subprocess.Popen([*cli,"apply",str(output/"long.json")],stdout=f,stderr=err)
        try:
            available(app,out)
            if signum==signal.SIGTERM:
                concurrent=cli_call("apply",seedless)
                results["concurrent_rejected"] = concurrent.returncode != 0 and "ativa" in concurrent.stderr
            app.send_signal(signum)
            code=app.wait(timeout=35)
            active = lab.state.exists()
            if signum==signal.SIGKILL:
                assert active
                stale=lab.verify()
                assert stale["profile"] is not None and not stale["lease"]["executor_alive"]
                first = cli_call("reset")
                assert first.returncode==0,first.stderr
            else:
                assert not active
            assert lab.verify()["profile"] is None
            return {"exit":code, "journal_before_recovery":active, "verified_restored":True}
        finally:
            if app.poll() is None:
                app.terminate()
                app.wait(timeout=40)
            with lock(guard,blocking=True):
                lab.reset()



try:
    write(output/"long.json",{**profile.values,"duration_s":120})
    with lock(guard):
        native_tc=lab.tc

        def fail_second(dev,*args):
            if dev["address"]=="10.229.44.2" and args[:2]==("qdisc","add"):
                raise RuntimeError("Falha injetada após a instalação da primeira fila.")
            return native_tc(dev,*args)

        try:
            with patch.object(lab,"tc",side_effect=fail_second):
                lab.apply(profile,"partial-test")
        except RuntimeError as error:
            assert "injetada" in str(error),str(error)
        else:
            raise RuntimeError("Falha parcial não ocorreu.")
        results["partial_rollback"] = lab.verify()["profile"] is None
    for signum in (signal.SIGINT,signal.SIGTERM,signal.SIGKILL):
        results[signal.Signals(signum).name] = interruption(signum)
        write(output/"results.json",results)

    invalid = {**profile.values,"link":"eth0; echo forbidden"}
    write(output/"invalid.json",invalid)
    trial = cli_call("apply",output/"invalid.json")
    results["invalid_rejected"] = trial.returncode!=0 and not lab.state.exists()
    results["reset_idempotent"] = json.loads(cli_call("reset").stdout)["changed"] is False
    write(output/"baseline-profile.json",{**profile.values,"delay_ms":0,"duration_s":1,"offset_s":.3})
    natural = cli_call("apply",output/"baseline-profile.json")
    assert natural.returncode==0,natural.stderr
    results["baseline_natural_expiry"] = lab.verify()["profile"] is None
    write(output/"results.json",results)
    with lock(guard):
        edge=lab.identity("edge1")
        lab.tc(edge,"qdisc","add","dev",edge["interface"],"root","handle","90:","tbf",
               "rate","5mbit","burst","16kb","latency","100ms")
        try:
            try:
                lab.apply(profile,"foreign-qdisc-test")
            except RuntimeError as exc:
                assert "preexistente" in str(exc)
            else:
                raise RuntimeError("Aceitou fila de outra operação.")
            idle=lab.reset()
            results["foreign_qdisc_untouched"]=(not idle["changed"] and
                any(q["handle"]=="90:" for q in lab.qdiscs(edge)))
        finally:
            lab.tc(edge,"qdisc","del","dev",edge["interface"],"root","handle","90:")
        lab.apply(profile,"restart-test")
        helper = lab.owners()["helpers"]["edge1"]
        docker("restart","-t","2",helper,seconds=18)
        survived=lab.verify()["profile"] is not None
        lab.reset("restart-test")
        results["helper_restart"]={"profile_survived":survived,"restored":lab.verify()["profile"] is None}
    write(output/"results.json",results)
finally:
    with lock(guard,blocking=True):
        lab.reset()
