"""Cliente do plano de controle. A mídia continua no Transport da 04.4."""
import asyncio
from collections import Counter
import re
import time

import aiohttp

from .http import NetworkError

EDGE_URLS = {"edge-01": "http://10.229.44.3", "edge-02": "http://10.229.44.4"}
CONTROL_URL = "http://10.229.44.7:8000"
HEX = re.compile(r"[a-f0-9]{32}")


class Routing:
    def __init__(self, run):
        self.run = run
        self.lock = asyncio.Lock()
        self.counts = Counter()
        self.http = None
        self.probe_task = None

    async def __aenter__(self):
        self.http = aiohttp.ClientSession(base_url=CONTROL_URL, trust_env=False,
            connector=aiohttp.TCPConnector(limit=8),
            timeout=aiohttp.ClientTimeout(total=1.5),
            headers={"X-MiniCDN-Control": "1"})
        self.http._retry_connection = False
        ready = asyncio.Event()
        self.probe_task = asyncio.create_task(self.maintain_probes(ready))
        try:
            await ready.wait()
        except asyncio.CancelledError:
            await self.__aexit__()
            raise
        return self

    async def __aexit__(self, *_error):
        self.probe_task.cancel()
        await asyncio.gather(self.probe_task, return_exceptions=True)
        await self.http.close()

    async def call(self, method, path, payload=None):
        try:
            async with self.http.request(method, path, json=payload, allow_redirects=False) as response:
                if response.status >= 300:
                    raise NetworkError(f"controller-http-{response.status}")
                return await response.json()
        except (aiohttp.ClientError, TimeoutError, ValueError) as error:
            raise NetworkError("controller-unavailable") from error

    async def probe(self, edge):
        started = time.monotonic()
        wire_started = None
        ok = False
        try:
            # Usa o mesmo conector/host da mídia, mas uma URI diagnóstica fora do corpus.
            transport = self.run.transport
            async with transport.sems[edge]:
                await transport.rate(edge)
                wire_started = time.monotonic()
                async with transport.client.get(
                    "http://" + ("edge1" if edge == "edge-01" else "edge2") + (":80/_diag/quick" if self.run.wan_quick else ":80/_diag/media"),
                    timeout=aiohttp.ClientTimeout(total=.8), allow_redirects=False, trace_request_ctx={},
                ) as response:
                    ok = response.status == 200 and await response.content.read(64) == b"mini-cdn-diagnostic-v1\n"
        except (aiohttp.ClientError, TimeoutError):
            pass
        ended = time.monotonic()
        latency_ms = min((ended - (wire_started or started)) * 1000, 5000)
        self.run.event("controller-probe", edge=edge, ok=ok, latency_ms=latency_ms,
                       limiter_wait_ms=((wire_started or ended) - started) * 1000)
        return {"edge": edge, "ok": ok, "latency_ms": latency_ms}

    async def maintain_probes(self, ready):
        while True:
            try:
                observations = await asyncio.gather(*(self.probe(edge) for edge in EDGE_URLS))
                await self.call("POST", "/api/observations", {"samples": observations})
            except NetworkError as error:
                self.run.event("controller-probe-report-unavailable", error=str(error))
            finally:
                ready.set()
            await asyncio.sleep(2)

    def allowed(self, destination):
        return [edge for edge in EDGE_URLS if (destination == "automatic" or destination == edge)
                and self.counts[edge] < self.run.scenario.cap(edge).clients]

    def validate(self, route, plan, allowed):
        edge = route.get("edge_id")
        asset = plan["asset"]
        suffixes = ("index.m3u8", "master.m3u8")
        prefix = "/videos/" + asset["media_id"] + "/" + asset["version"] + "/"
        if (edge not in allowed or route.get("base_url") != EDGE_URLS[edge]
                or route.get("manifest_path") not in {prefix + suffix for suffix in suffixes}
                or route["manifest_path"] != plan["objects"][0]["path"]
                or any(not HEX.fullmatch(route.get(key, "")) for key in ("session_id", "decision_id"))):
            raise NetworkError("controller-invalid-route")
        return edge

    async def open(self, group, plan):
        async with self.lock:
            allowed = self.allowed(group.destination)
            if not allowed:
                raise NetworkError("destination-client-limit")
            asset = plan["asset"]
            point = None if group.destination == "automatic" else group.destination
            request = asyncio.create_task(self.call("POST", "/api/sessions", {
                **asset, "target": point, "allowed_edges": allowed,
                "run_id": self.run.id, "seed": self.run.scenario.seed,
                "policy": group.policy if point is None else "manual",
            }))
            try:
                route = await asyncio.shield(request)
            except asyncio.CancelledError:
                try:
                    route = await request
                    await self.call("DELETE", "/api/sessions/" + route["session_id"])
                except NetworkError:
                    pass
                raise
            try:
                edge = self.validate(route, plan, allowed)
            except NetworkError:
                if HEX.fullmatch(route.get("session_id", "")):
                    await self.close(route, allocated=False)
                raise
            self.counts[edge] += 1
            self.run.event("route_assigned", **plan["asset"], group_id=group.id, client_id=plan["client_id"], **route)
            return route

    async def reassign(self, route, group, plan):
        async with self.lock:
            allowed = self.allowed("automatic")
            if not allowed:
                raise NetworkError("destination-client-limit")
            new = await self.call("POST", f"/api/sessions/{route['session_id']}/reassign", {
                "decision_id": route["decision_id"], "allowed_edges": allowed,
            })
            edge = self.validate(new, plan, allowed)
            if new["session_id"] != route["session_id"] or edge == route["edge_id"]:
                raise NetworkError("controller-invalid-reassignment")
            self.counts[route["edge_id"]] -= 1
            self.counts[edge] += 1
            route.update(new)
            self.run.event("route_reassigned", **plan["asset"], group_id=group.id, client_id=plan["client_id"], **route)

    async def close(self, route, allocated=True):
        if allocated:
            self.counts[route["edge_id"]] -= 1
        try:
            await self.call("DELETE", "/api/sessions/" + route["session_id"])
        except NetworkError as error:
            self.run.event("controller-close-failed", session_id=route["session_id"], error=str(error))

    async def report(self, route, samples, heartbeat=False):
        sid = route["session_id"]
        try:
            if samples:
                await self.call("POST", f"/api/sessions/{sid}/metrics", {"samples": samples[:12]})
                del samples[:12]
            if heartbeat:
                await self.call("POST", f"/api/sessions/{sid}/heartbeat", {"state": "active"})
        except NetworkError as error:
            self.run.event("controller-telemetry-failed", session_id=sid, error=str(error))

    async def maintain(self, route, samples):
        last = 0
        while True:
            now = time.monotonic()
            heartbeat = now - last >= route["heartbeat_s"] - .1
            await self.report(route, samples, heartbeat)
            if heartbeat:
                last = now
            await asyncio.sleep(1)

    @staticmethod
    def metric(route, row, samples):
        if not row["requested"] or row["cancelled"] or len(samples) >= 24:
            return
        if row["error"] in ("byte-limit", "manifest-changed", "encoding-refused"):
            return
        outcome = "timeout" if row["timeout"] else "ok" if not row["error"] else "http" if row["status"] else "network"
        profile = row["representation"]
        samples.append({
            "decision_id": route["decision_id"], "request_id": row["request_id"], "status": row["status"],
            "cache": row["cache_status"], "bytes": row["bytes"], "ttfb_ms": row["first_body_ms"],
            "total_ms": row["total_ms"], "body_ms": row["body_ms"], "segment": row["kind"] == "segment",
            "profile": profile if profile != "fixed" else None, "outcome": outcome,
        })
