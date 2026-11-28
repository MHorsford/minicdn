
"""Falhas HTTP em loopback, dentro do contêiner isolado do gerador."""
import asyncio
import hashlib
import re

from aiohttp import web
from pydantic import ValidationError

from loadgen import hls
from loadgen.engine import make_plan
from loadgen.http import HOSTS, NetworkError, Transport, url_for
from loadgen.scenario import Scenario

BASE = "/videos/" + "a"*32 + "/" + "b"*32
SPEC = {"schema_version":1,"name":"faults","seed":7,
        "groups":[{"id":"g","clients":1,"destination":"origin","workload":"paced",
                   "assets":[{"media_id":"a"*32,"version":"b"*32,"profile":"fixed"}]}]}
MANIFEST = b"#EXTM3U\n#EXT-X-PLAYLIST-TYPE:VOD\n#EXTINF:2.000,\nsegment00000.ts\n#EXT-X-ENDLIST\n"


def validation():
    for bad in ("/../index.m3u8", BASE+"?query", "https://example.invalid/manifest.m3u8"):
        try:
            url_for("origin",bad)
        except ValueError:
            continue
        raise AssertionError(bad)
    for change in ({"destination":"automatic"},{"destination":"https://outside.invalid"}):
        try:
            Scenario.model_validate({**SPEC,"groups":[{**SPEC["groups"][0],**change}]})
        except ValidationError:
            continue
        raise AssertionError(change)
    for playlist in (MANIFEST.replace(b"#EXT-X-ENDLIST",b""), MANIFEST.replace(b"segment00000.ts",b"../segment00000.ts"),
                     MANIFEST.replace(b"#EXTINF:",b'#EXT-X-KEY:URI="https://outside.invalid/key"\n#EXTINF:')):
        try:
            hls.segments(playlist)
        except ValueError:
            continue
        raise AssertionError(playlist)
    d=Scenario.model_validate(SPEC)
    g=d.groups[0].model_copy(update={"arrival":"random","spread_s":2})
    library={("a"*32,"b"*32,"fixed"): ([(BASE+"/index.m3u8",MANIFEST)],[(BASE+"/segment00000.ts",2)])}
    assert make_plan(g,1,7,library)==make_plan(g,1,7,library)
    assert make_plan(g,1,7,library)!=make_plan(g,1,8,library)
    print("Política de destinos, tags proibidas e seed: OK.")


async def failures():
    observed=[]
    connected=asyncio.Event()
    remote=asyncio.Event()

    async def route(req):
        observed.append(req.path)
        number=req.path.rsplit("/",1)[-1]
        if number=="segment00000.ts":
            return web.Response(status=503)
        if number=="segment00001.ts":
            raise web.HTTPFound(location="/should-not-follow")
        if number=="segment00002.ts":
            await asyncio.sleep(.6)
            return web.Response(body=b"temp")
        if number=="segment00003.ts":
            resp=web.StreamResponse()
            await resp.prepare(req)
            try:
                while True:
                    await resp.write(b"x"*1024)
                    connected.set()
                    await asyncio.sleep(.015)
            except (ConnectionError, asyncio.CancelledError):
                remote.set()
            return resp
        return web.Response(body=b"x" * 1100000)

    app=web.Application()
    app.router.add_get("/{path:.*}",route)
    runner=web.AppRunner(app,shutdown_timeout=.8)
    await runner.setup()
    site=web.TCPSite(runner,"127.0.0.1",8129)
    await site.start()
    # Alteração restrita a este processo de teste, sem tocar na allowlist da API.
    original=HOSTS["origin"]
    HOSTS["origin"]=("127.0.0.1",8129)
    data=[]
    scenario=Scenario.model_validate({**SPEC,"timeout_s":.17,"retries":1,"retry_delay_s":.05})
    clock=asyncio.get_running_loop().time
    context=dict(phase="demand",demand_id="test")
    try:
        async with Transport(scenario,data.append,clock()) as http:
            for n, reason, count in ((0,"http-503",2),(1,"redirect-refused",1),(2,"timeout",2)):
                size=len(data)
                try:
                    await http.get("origin",f"{BASE}/segment{n:05d}.ts",context)
                except NetworkError as err:
                    assert str(err)==reason,(err,reason)
                else:
                    raise AssertionError(reason)
                assert len(data)-size==count
                assert all(row["error"]==reason for row in data[size:])
            task=asyncio.create_task(http.get("origin",BASE+"/segment00003.ts",context))
            await asyncio.wait_for(connected.wait(),1)
            assert http.active == 1
            task.cancel()
            result=await asyncio.gather(task,return_exceptions=True)
            assert isinstance(result[0],asyncio.CancelledError) and http.active == 0
            assert data[-1]["requested"] and data[-1]["cancelled"]
            await asyncio.wait_for(remote.wait(),1)
            assert "/should-not-follow" not in observed
        assert http.client.closed
        scenario=Scenario.model_validate({**SPEC,"global_limits":{"mib":1},"destinations":{"origin":{"mib":1}}})
        async with Transport(scenario,data.append,clock()) as http:
            try:
                await http.get("origin",BASE+"/segment00004.ts",context)
            except NetworkError as err:
                assert str(err)=="byte-limit"
            else:
                raise AssertionError("Byte limit")
            assert http.total==1048576 and http.used["origin"]==1048576
        scenario=Scenario.model_validate({**SPEC,"timeout_s":2,"global_limits":{"connections":1},
                                         "destinations":{"origin":{"connections":2}}})
        first=len(data)
        async with Transport(scenario,data.append,clock()) as http:
            await asyncio.gather(*(http.get("origin",BASE+"/segment00002.ts",context) for _ in range(2)))
            assert http.peak==2 and http.active==0
            assert any((row["pool_ms"] or 0)>100 for row in data[first:])
        scenario = Scenario.model_validate({
            **SPEC, "timeout_s": .3, "retries": 1,
            "destinations": {"origin": {"timeout_s": .1, "retries": 0},
                             "edge-01": {"timeout_s": 12, "retries": 2}}
        })
        assert scenario.request_limits("edge-01") == (.3, 1)
        assert scenario.request_limits("edge-02") == (.3, 1)
        async with Transport(scenario, data.append, clock()) as http:
            for segment, reason in ((0, "http-503"), (2, "timeout")):
                first = len(data)
                try:
                    await http.get("origin", f"{BASE}/segment{segment:05d}.ts", context)
                except NetworkError as error:
                    assert str(error) == reason
                else:
                    raise AssertionError(reason)
                trace = data[first:]
                assert len(trace) == 1 and trace[0]["retry_limit"] == 0
                assert trace[0]["timeout_budget_s"] == .1
        print("Timeout específico de 100 ms e zero retries aplicados. Limites globais não podem ser ampliados por destino.")
        print("Duas tarefas HTTP e uma conexão. Espera pelo pool observada.")
        print("503 com 2 tentativas, 302 sem follow, timeout com 2 tentativas, cancelamento em voo observado no servidor, 1 MiB respeitado.")
    finally:
        HOSTS["origin"]=original
        await runner.cleanup()


if __name__=="__main__":
    validation()
    asyncio.run(failures())
