
"""Exercita os contratos HTTP do gerador no loopback do contêiner."""
import asyncio
import json
from pathlib import Path
import aiohttp

RUN="/runs/load-explore"


async def main():
    spec=json.loads(Path("scenarios/exploratory.json").read_text())
    group=json.loads(Path("scenarios/additional-group.json").read_text())
    async with aiohttp.ClientSession(base_url="http://127.0.0.1:8110",timeout=aiohttp.ClientTimeout(total=6)) as s:
        async def call(method,path,code=200,body=None):
            async with s.request(method,path,json=body) as r:
                assert r.status==code,(method,path,r.status,await r.text())
                return await r.json() if code<400 else None

        await call("POST","/runs",202,dict(run_id="load-explore",scenario=spec))
        await call("POST","/runs",200,dict(run_id="load-explore",scenario=spec))
        async with asyncio.timeout(8):
            while (await call("GET",RUN))["status"]=="preparing":
                await asyncio.sleep(.1)
        await call("PUT",RUN+"/groups/segundo",body=group)
        await call("PATCH",RUN+"/groups/principal",body={"clients":4})
        reduced=await call("PATCH",RUN+"/groups/principal",body={"clients":2})
        assert reduced["groups"]["principal"]["configured"]==2
        assert reduced["groups"]["segundo"]["configured"]==2
        await asyncio.sleep(2)
        assert (await call("GET",RUN))["groups"]["segundo"]["attempts"]>0
        await call("DELETE",RUN+"/groups/segundo")
        await call("DELETE",RUN+"/groups/segundo")
        end=await call("DELETE",RUN)
        assert end["status"]=="cancelled" and all(
            not value["active"] and not value["starting"] for value in end["groups"].values())
        assert (await call("DELETE",RUN))==end
        print(json.dumps(end,ensure_ascii=False))


asyncio.run(main())
