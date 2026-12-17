
"""Entrada para CLI, gerenciamento local e consolidação offline."""
import argparse
import asyncio
import json
import signal
import sys
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4

from aiohttp import web
from pydantic import Field

from .engine import Run
from .report import render
from .scenario import Group, Model, Name, Scenario

ROOT = Path("/results")
PORT = 8110


class SealedScenario(Scenario):
    groups: list[Group] = Field(max_length=10)


class Start(Model):
    run_id: Name
    scenario: Scenario | SealedScenario
    trace: list[dict] | None = Field(default=None, max_length=20)
    plan_only: bool = False
    wan_quick: bool = False
    sealed_origin: str | None = Field(default=None, pattern=r"^http://127\.0\.0\.1:[0-9]{4,5}$")


class Resize(Model):
    clients: int = Field(ge=0, le=20)


def opened(run):
    return run.active_run is not None and not run.active_run.done()


async def cancel(run):
    if opened(run) and run.status in ("preparing","running"):
        run.active_run.cancel()
        await asyncio.gather(run.active_run,return_exceptions=True)


def serve():
    runs = {}

    @web.middleware
    async def errors(request, handler):
        try:
            return await handler(request)
        except KeyError:
            raise web.HTTPNotFound(text="Execução ou grupo inexistente.") from None
        except (ValueError, TypeError, FileExistsError) as exc:
            if hasattr(exc,"error_count"):
                raise web.HTTPBadRequest(text="Parâmetros fora do contrato.") from None
            raise web.HTTPConflict(text=str(exc)) from None

    async def create(request):
        conf = Start.model_validate(await request.json())
        if conf.run_id in runs:
            run = runs[conf.run_id]
            if run.scenario != conf.scenario or run.trace_in != conf.trace or run.plan_only != conf.plan_only or run.wan_quick != conf.wan_quick or run.sealed_origin != conf.sealed_origin:
                raise ValueError("ID já usado com outro cenário.")
            return web.json_response(run.snapshot())
        if any(opened(run) for run in runs.values()):
            raise ValueError("Uma execução por vez no gerador.")
        if (conf.trace is not None or conf.plan_only) and conf.scenario.mode != "frozen":
            raise ValueError("Trace e planejamento exigem modo congelado.")
        if conf.wan_quick and (conf.scenario.mode != "exploratory" or conf.plan_only
                               or conf.sealed_origin or conf.trace is not None
                               or len(conf.scenario.groups) != 1
                               or conf.scenario.retries > 2
                               or any(group.loop for group in conf.scenario.groups)):
            raise ValueError("Clientes WAN rápidos exigem uma demanda exploratória limitada.")
        if not conf.sealed_origin and not conf.scenario.groups:
            raise ValueError("Informe pelo menos um grupo inicial.")
        if conf.sealed_origin and (conf.wan_quick or conf.plan_only or conf.scenario.mode != "exploratory"
                                   or conf.scenario.groups or conf.scenario.retries):
            raise ValueError("O gerador selado inicia vazio, sem retries.")
        run = Run(conf.run_id, conf.scenario, ROOT, conf.trace, plan_only=conf.plan_only,
                  wan_quick=conf.wan_quick, sealed_origin=conf.sealed_origin)
        runs[run.id]=run
        run.active_run=asyncio.create_task(run.execute())
        # Deixa o motor registrar a abertura antes de aceitar cancelamento por HTTP.
        await asyncio.sleep(0)
        return web.json_response(run.snapshot(),status=202)

    def current(request):
        return runs[request.match_info["run"]]

    async def status(request):
        return web.json_response(current(request).snapshot())

    async def resize(request):
        run=current(request)
        change=Resize.model_validate(await request.json())
        await run.resize(request.match_info["group"],change.clients)
        return web.json_response(run.snapshot())

    async def add(request):
        run=current(request)
        group=Group.model_validate(await request.json())
        if group.id != request.match_info["group"]:
            raise ValueError("IDs do corpo e caminho devem coincidir.")
        await run.add_group(group)
        return web.json_response(run.snapshot())

    async def stop_group(request):
        run=current(request)
        await run.resize(request.match_info["group"],0,stop=True)
        return web.json_response(run.snapshot())

    async def stop(request):
        run=current(request)
        await cancel(run)
        return web.json_response(run.snapshot())

    async def shutdown(_app):
        await asyncio.gather(*(cancel(run) for run in runs.values()))

    async def health(_request):
        return web.json_response({"status":"ok"})

    app=web.Application(middlewares=[errors],client_max_size=1024 * 1024)
    app.add_routes([web.get("/healthz",health),web.post("/runs",create),web.get("/runs/{run}",status),
                    web.delete("/runs/{run}",stop),web.put("/runs/{run}/groups/{group}",add),
                    web.patch("/runs/{run}/groups/{group}",resize),
                    web.delete("/runs/{run}/groups/{group}",stop_group)])
    app.on_shutdown.append(shutdown)
    web.run_app(app,host="127.0.0.1",port=PORT,access_log=None,shutdown_timeout=8,print=None)


async def execute(conf, trace):
    run=Run(conf.run_id,conf.scenario,ROOT,trace)
    loop=asyncio.get_running_loop()
    run.active_run=asyncio.create_task(run.execute())
    for sig in (signal.SIGINT,signal.SIGTERM):
        loop.add_signal_handler(sig,lambda: asyncio.create_task(cancel(run)))
    result=await run.active_run
    print(json.dumps({"state":run.snapshot(),"summary":result},ensure_ascii=False))
    return int(run.status=="failed")


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def control(args):
    method={"start":"POST","status":"GET","cancel":"DELETE","resize":"PATCH","stop-group":"DELETE","add-group":"PUT"}
    payload = None
    if args.action=="start":
        body=Start.model_validate(dict(run_id=args.run_id,scenario=load(args.value)))
        path="/runs"
        payload=body.model_dump_json()
    else:
        # Validação idêntica à definição de nomes dos cenários.
        from pydantic import TypeAdapter
        name=TypeAdapter(Name)
        path="/runs/"+name.validate_python(args.run_id)
        if args.action in ("resize","add-group","stop-group"):
            path+="/groups/"+name.validate_python(args.group)
        if args.action=="resize":
            payload=Resize(clients=int(args.value)).model_dump_json()
        elif args.action=="add-group":
            payload=Group.model_validate(load(args.value)).model_dump_json()
    request=Request(f"http://127.0.0.1:{PORT}"+path,data=payload.encode() if payload else None,
                    method=method[args.action],headers={"Content-Type":"application/json"})
    try:
        with urlopen(request,timeout=23) as response:
            print(response.read().decode())
    except HTTPError as error:
        print(f"HTTP {error.code}: {error.read().decode()}",file=sys.stderr)
        return 1
    return 0


def main():
    parser=argparse.ArgumentParser(description="Gerador HTTP para o laboratório Mini-CDN")
    commands=parser.add_subparsers(dest="command",required=True)
    commands.add_parser("serve")
    run=commands.add_parser("run")
    run.add_argument("scenario")
    run.add_argument("--run-id",default=None)
    run.add_argument("--trace-in")
    summary=commands.add_parser("summarize")
    summary.add_argument("directory")
    ctl=commands.add_parser("ctl")
    ctl.add_argument("action",choices=("start","status","cancel","resize","stop-group","add-group"))
    ctl.add_argument("run_id")
    ctl.add_argument("--group")
    ctl.add_argument("--value")
    args=parser.parse_args()
    if args.command=="serve":
        serve()
        return 0
    if args.command=="ctl":
        return control(args)
    if args.command=="summarize":
        print(json.dumps(render(args.directory),ensure_ascii=False))
        return 0
    conf=Start.model_validate(dict(run_id=args.run_id or uuid4().hex,scenario=load(args.scenario)))
    if args.trace_in and conf.scenario.mode!="frozen":
        parser.error("Reexecução de trace exige modo frozen.")
    return asyncio.run(execute(conf,load(args.trace_in) if args.trace_in else None))


if __name__=="__main__":
    sys.exit(main())
