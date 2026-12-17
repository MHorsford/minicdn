
"""Transporte com destinos fixos, orçamento e telemetria por tentativa."""
import asyncio
from collections import Counter
from datetime import datetime, timezone
import hashlib
import os
import re
import socket

import aiohttp
from aiohttp.abc import AbstractResolver

from .hls import MEDIA
from .scenario import DESTS

HOSTS = {"origin": ("origin", 80), "edge-01": ("edge1", 80), "edge-02": ("edge2", 80),
         "catalog": ("catalog", 8000)}
IPS = {"origin": "10.229.44.2", "edge1": "10.229.44.3", "edge2": "10.229.44.4", "catalog": "10.229.44.5"}
if os.getenv("EXPERIMENT_WAN") == "1":
    HOSTS["catalog"] = HOSTS["origin"]
MIB = 1024**2
CATALOG = re.compile(r"/api/v1/catalog\?limit=20(?:&after=[a-f0-9]{32})?")
CACHE = {"HIT", "MISS", "EXPIRED", "REVALIDATED", "STALE", "UPDATING", "BYPASS", "DISABLED", "NONE"}


class NetworkError(Exception):
    def __init__(self, reason, retry=False):
        super().__init__(reason)
        self.retry = retry


class BudgetError(NetworkError):
    def __init__(self):
        super().__init__("byte-limit")


class PinnedResolver(AbstractResolver):
    async def resolve(self, host, port=0, family=socket.AF_INET):
        if host not in IPS:
            raise OSError("Host fora da rede do laboratório.")
        return [dict(hostname=host, host=IPS[host], port=port, family=socket.AF_INET,
                     proto=socket.IPPROTO_TCP, flags=socket.AI_NUMERICHOST)]

    async def close(self):
        pass


def url_for(destination, path):
    if destination not in HOSTS or not (CATALOG if destination == "catalog" else MEDIA).fullmatch(path):
        raise ValueError("Destino ou caminho fora da política do laboratório.")
    host, port = HOSTS[destination]
    return f"http://{host}:{port}{path}"


def trace_config():
    config = aiohttp.TraceConfig()
    for signal, key in (
        ("connection_queued_start", "pool_start"), ("connection_queued_end", "pool_end"),
        ("dns_resolvehost_start", "dns_start"), ("dns_resolvehost_end", "dns_end"),
        ("connection_create_start", "conn_start"), ("connection_create_end", "conn_end"),
        ("request_headers_sent", "headers_sent"),
        ("connection_reuseconn", "reuse"), ("dns_cache_hit", "dns_cache"),
    ):
        async def callback(_session, context, _event, key=key):
            context.trace_request_ctx[key] = asyncio.get_running_loop().time()
        getattr(config, f"on_{signal}").append(callback)
    return config


def elapsed(start, end):
    return None if start is None or end is None else round((end - start) * 1000, 4)


def require_lab():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        try:
            probe.bind(("10.229.44.6", 0))
        except OSError as err:
            raise ValueError("Execute o gerador no contêiner da rede de laboratório.") from err


class Transport:
    def __init__(self, scenario, write, started, *, wan_quick=False, sealed_origin=None):
        self.scenario = scenario
        self.write = write
        self.started = started
        self.wan_quick = wan_quick
        self.sealed_origin = sealed_origin
        self.clock = asyncio.get_running_loop().time
        self.sems = {d: asyncio.Semaphore(scenario.cap(d).connections) for d in DESTS}
        self.used = Counter()
        self.reserved = Counter()
        self.total = 0
        self.granted = 0
        self.next_global = 0
        self.next_dest = {}
        self.active = 0
        self.peak = 0

    async def __aenter__(self):
        require_lab()
        headers = {"Accept-Encoding": "identity"}
        if self.sealed_origin:
            headers.update({"Origin": self.sealed_origin, "Accept": "application/vnd.minicdn.run-experimental",
                            "Cache-Control": "no-cache", "Pragma": "no-cache"})
        elif self.wan_quick:
            headers["Origin"] = "http://127.0.0.1:8090"
        self.client = aiohttp.ClientSession(
            connector=aiohttp.TCPConnector(limit=self.scenario.global_limits.connections, resolver=PinnedResolver()),
            trace_configs=[trace_config()], trust_env=False, auto_decompress=False,
            cookie_jar=aiohttp.DummyCookieJar(), headers=headers,
            read_bufsize=16384,
        )
        # aiohttp 3.14.5 repete GET quando uma conexão persistente cai. O contrato
        # experimental registra cada tentativa, então só o nosso retry é admitido.
        self.client._retry_connection = False
        return self

    async def __aexit__(self, *_error):
        await self.client.close()

    def offset(self, value):
        return elapsed(self.started, value)

    async def rate(self, point):
        while True:
            now = self.clock()
            due = max(self.next_global, self.next_dest.get(point, 0))
            if now >= due:
                self.next_global = now + 1 / self.scenario.global_limits.rps
                self.next_dest[point] = now + 1 / self.scenario.cap(point).rps
                return
            await asyncio.sleep(due - now)

    async def read(self, response, point):
        amount = min(16384, self.scenario.global_limits.mib * MIB - self.total - self.granted,
                     self.scenario.cap(point).mib * MIB - self.used[point] - self.reserved[point])
        if amount <= 0:
            if (self.total >= self.scenario.global_limits.mib*MIB or
                    self.used[point] >= self.scenario.cap(point).mib*MIB):
                raise BudgetError()
            # Outra leitura pode devolver créditos que reservou provisoriamente.
            await asyncio.sleep(.005)
            return None
        self.granted += amount
        self.reserved[point] += amount
        try:
            chunk = await response.content.read(amount)
            self.total += len(chunk)
            self.used[point] += len(chunk)
            return chunk
        finally:
            self.granted -= amount
            self.reserved[point] -= amount

    async def get(self, destination, path, context, *, planning=False, expected_sha=None):
        url = url_for(destination, path)
        point = "origin" if destination == "catalog" else destination
        timeout_s, retries = self.scenario.request_limits(point)
        request_timeout = aiohttp.ClientTimeout(
            total=timeout_s, connect=timeout_s, sock_read=timeout_s, ceil_threshold=20,
        )
        for attempt in range(1, retries + 2):
            try:
                return await self.attempt(url, path, destination, point, context, attempt, planning, expected_sha,
                                          request_timeout, retries)
            except NetworkError as error:
                # No quick WAN, só a indisponibilidade temporária é repetida.
                # Não repetir 403, 429, mídia inválida ou limites de bytes.
                if (not error.retry or attempt > retries or
                        (self.wan_quick and str(error) != "http-503")):
                    raise
                await asyncio.sleep(self.scenario.retry_delay_s)

    async def attempt(self, url, path, destination, point, context, number, keep, expected_sha, timeout, retries):
        queued = self.clock()
        started = headers = first = None
        utc = None
        trace = {}
        status = received = None
        size = 0
        body = bytearray() if keep else None
        sha = hashlib.sha256()
        error = None
        cache_status = edge_id = request_id = None
        try:
            async with self.sems[point]:
                await self.rate(point)
                started = self.clock()
                utc = datetime.now(timezone.utc).isoformat()
                self.active += 1
                self.peak = max(self.peak, self.active)
                try:
                    quick_headers = ({"X-MiniCDN-Quick": "1"}
                                     if self.wan_quick and destination == "origin" else None)
                    async with self.client.get(url, timeout=timeout, allow_redirects=False,
                                               headers=quick_headers, trace_request_ctx=trace) as received:
                        headers = self.clock()
                        status = received.status
                        cache = received.headers.get("X-Cache-Status")
                        edge = received.headers.get("X-Edge-ID")
                        req = received.headers.get("X-Request-ID", "")
                        cache_status = cache if cache in CACHE else None
                        edge_id = edge if edge in ("edge-01", "edge-02") else None
                        request_id = req if re.fullmatch(r"[a-f0-9]{32}", req) else None
                        if self.sealed_origin and (status != 200 or cache != "HIT"):
                            raise NetworkError("sealed-cache-unverified")
                        # Exige resposta local identificada na recompilação do trace R.
                        if context.get("routing_require_hit") and (status != 200 or cache != "HIT"
                                                                   or edge_id != destination):
                            raise NetworkError("routing-sealed-cache-unverified")
                        if 300 <= status < 400:
                            raise NetworkError("redirect-refused")
                        if status != 200:
                            raise NetworkError(f"http-{status}", status in (408, 429, 500, 502, 503, 504))
                        if received.headers.get("Content-Encoding", "identity") != "identity":
                            raise NetworkError("encoding-refused")
                        while not received.content.at_eof():
                            chunk = await self.read(received, point)
                            if not chunk:
                                continue
                            if first is None:
                                first = self.clock()
                            size += len(chunk)
                            sha.update(chunk)
                            if keep:
                                if size > 262144:
                                    raise NetworkError("metadata-limit")
                                body.extend(chunk)
                        if not size:
                            raise NetworkError("empty-body")
                        if expected_sha and sha.hexdigest() != expected_sha:
                            raise NetworkError("manifest-changed")
                finally:
                    self.active -= 1
            return bytes(body) if keep else None
        except asyncio.CancelledError:
            error = "cancelled"
            raise
        except (TimeoutError, aiohttp.ClientError) as exc:
            error = "timeout" if isinstance(exc, TimeoutError) else type(exc).__name__
            raise NetworkError(error, True) from exc
        except NetworkError as exc:
            error = str(exc)
            raise
        finally:
            end = self.clock()
            total = elapsed(started, end)
            body_ms = elapsed(first, end)
            effective = self.offset(started)
            due = context.get("planned_ms")
            self.write({
                **context, "attempt": number, "requested": started is not None, "timestamp_utc": utc,
                "started_ms": effective, "wire_started_ms": self.offset(trace.get("headers_sent")),
                "completed_ms": self.offset(end), "method": "GET", "path": path,
                "destination": destination, "observed_edge": edge_id, "status": status,
                "request_id": request_id, "cache_status": cache_status,
                "lateness_ms": None if effective is None or due is None else round(max(0, effective-due), 4),
                "admission_ms": elapsed(queued, started),
                "pool_ms": elapsed(trace.get("pool_start"), trace.get("pool_end")),
                "resolver_ms": elapsed(trace.get("dns_start"), trace.get("dns_end")),
                "connection_ms": elapsed(trace.get("conn_start"), trace.get("conn_end")),
                "connection_reused": bool("reuse" in trace) if started is not None else None,
                "tls_ms": None, "headers_ms": elapsed(started, headers), "first_body_ms": elapsed(started, first),
                "body_ms": body_ms, "total_ms": total, "bytes": size,
                "body_bps": size * 8000/body_ms if not error and body_ms else None,
                "total_bps": size * 8000/total if not error and total else None,
                "sha256": sha.hexdigest() if size and not error else None,
                "error": error, "cancelled": error == "cancelled", "timeout": error == "timeout",
                "timeout_budget_s": timeout.total, "retry_limit": retries,
            })
