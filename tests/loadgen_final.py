
"""Regressão dirigida do bloqueio compartilhado e timestamps no fio."""
import asyncio
import json
from pathlib import Path
import sys

from aiohttp import ClientSession, ClientTimeout


async def cli(*args):
    p=await asyncio.create_subprocess_exec(sys.executable,"-m","loadgen",*args,
                                           stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.PIPE)
    async with asyncio.timeout(15):
        out,err=await p.communicate()
    return p.returncode,out,err


async def main():
    spec=json.loads(Path("scenarios/exploratory.json").read_text())
    async with ClientSession(base_url="http://127.0.0.1:8110",timeout=ClientTimeout(total=6)) as api:
        path="/runs/lock-api"
        async with api.post("/runs",json={"run_id":"lock-api","scenario":spec}) as r:
            assert r.status==202
        code,out,err=await cli("run","scenarios/one.json","--run-id","lock-denied")
        assert code and b"execu" in err and not Path("/results/lock-denied").exists()
        async with api.delete(path) as r:
            status=await r.json()
            assert status["status"]=="cancelled"
        assert json.loads(Path("/results/lock-api/manifest.json").read_text())["active_at_close"]==0
    code,out,err=await cli("run","scenarios/one.json","--run-id","final-one")
    assert code==0,err
    data=json.loads(out)
    assert data["summary"]["successful_attempts"]==6
    rows=json.loads(Path("/results/final-one/requests.json").read_text())
    served=[r for r in rows if r["phase"]=="demand"]
    assert all(r["wire_started_ms"]>=r["started_ms"] and r["headers_ms"]>=0 for r in served)
    m=json.loads(Path("/results/final-one/manifest.json").read_text())
    assert m["runtime"]["aiohttp"]=="3.14.5"
    print("CLI recusada enquanto API controla o motor. Lock liberado após cancelamento.")
    print("6 requisições posteriores com timestamp no fio e manifesto da versão efetiva.")


asyncio.run(main())
