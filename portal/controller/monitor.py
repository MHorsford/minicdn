"""Sondas limitadas, catálogo validado e leitura incremental de logs locais."""
import asyncio
from collections import deque
from dataclasses import dataclass
import json
import math
import os
from pathlib import Path
import re
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, ProxyHandler, build_opener

from .settings import CATALOG, DIAGNOSTIC, NODES, PROBE_BODY

HEX = re.compile(r"[a-f0-9]{32}")
MANIFEST = re.compile(r"/videos/([a-f0-9]{32})/([a-f0-9]{32})/(index|master)\.m3u8")
MEDIA = re.compile(r"/videos/[a-f0-9]{32}/[a-f0-9]{32}/(?:(?:360p|480p|720p)/)?(?:index\.m3u8|master\.m3u8|segment\d{5}\.ts)")
CACHE_STATES = {"HIT", "MISS", "EXPIRED", "UPDATING", "STALE", "REVALIDATED"}
STATUS = re.compile(
    r"Active connections:\s+(\d+)\s+server accepts handled requests\s+\d+\s+\d+\s+(\d+)"
    r"\s+Reading:\s+(\d+)\s+Writing:\s+(\d+)\s+Waiting:\s+(\d+)\s*"
)
LOG_BYTES = 256 * 1024
WAN = os.getenv("EXPERIMENT_WAN") == "1"
PLATFORM = Path("/experiments/platform.json")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def fetch(url, expected=None, limit=4096):
    now = time.monotonic()
    try:
        opener = build_opener(ProxyHandler({}), NoRedirect())
        with opener.open(url, timeout=.8) as response:
            elapsed = (time.monotonic() - now) * 1000
            data = response.read(limit + 1)
            ok = response.status == 200 and len(data) <= limit and (expected is None or data == expected)
            return {"ok": ok, "latency_ms": round(elapsed, 3), "status": response.status, "timeout": False}, data
    except (OSError, HTTPError, URLError) as exc:
        return {"ok": False, "latency_ms": None, "status": getattr(exc, "code", None),
                "timeout": isinstance(getattr(exc, "reason", exc), TimeoutError)}, b""


def catalogue(base=CATALOG):
    assets = {}
    cursor = ""
    for _ in range(12):
        params = {"limit": 20}
        if cursor:
            params["after"] = cursor
        result, body = fetch(f"{base}?{urlencode(params)}", limit=64 * 1024)
        if not result["ok"]:
            return None
        try:
            page = json.loads(body)
            items = page["items"]
            if not isinstance(items, list) or len(items) > 20:
                return None
            last = cursor
            for item in items:
                match = MANIFEST.fullmatch(item["manifest_path"])
                if not match or match[1] != item["id"] or match[1] <= last:
                    return None
                kind = "adaptive" if match[3] == "master" else "fixed"
                if item["stream_type"] != kind:
                    return None
                profiles = {entry["profile"] for entry in item["qualities"]} if kind == "adaptive" else {"fixed"}
                if kind == "adaptive":
                    if not 2 <= len(profiles) <= 3 or profiles - {"360p", "480p", "720p"}:
                        return None
                    profiles.add("auto")
                assets[(match[1], match[2])] = (item["manifest_path"], profiles)
                last = match[1]
            next_cursor = page["next_after"]
            if next_cursor is None:
                return assets
            if next_cursor != last or last <= cursor:
                return None
            cursor = next_cursor
        except (KeyError, TypeError, ValueError):
            return None
    return None


@dataclass
class Health:
    state: str = "unknown"
    consecutive_successes: int = 0
    consecutive_failures: int = 0
    sample: dict | None = None
    at: float | None = None

    def update(self, sample, now, settings):
        self.sample = sample
        self.at = now
        self.consecutive_successes = self.consecutive_successes + 1 if sample["ok"] else 0
        self.consecutive_failures = self.consecutive_failures + 1 if not sample["ok"] else 0
        if self.consecutive_failures >= settings.failures:
            self.state = "down"
        if self.consecutive_successes >= settings.successes:
            self.state = "up"

    def status(self, now, window):
        age = None if self.at is None else max(0, now - self.at)
        return {"state": self.state if age is not None and age <= window else "unknown",
                "last": self.sample, "age_s": age,
                "successes": self.consecutive_successes, "failures": self.consecutive_failures}


class EdgeLog:
    def __init__(self, filename, edge):
        self.path = Path(filename)
        self.edge = edge
        self.identity = None
        self.offset = 0
        self.rows = deque(maxlen=12000)
        self.seen = {}
        self.delivery_failures = {}
        self.available = False
        self.invalid = 0
        self.duplicates = 0

    def read(self, now, window):
        self.seen = {key: stamp for key, stamp in self.seen.items() if stamp > now - window}
        self.delivery_failures = {key: row for key, row in self.delivery_failures.items() if row[0] > now-window}
        try:
            with self.path.open("rb") as file:
                stat = os.fstat(file.fileno())
                identity = (stat.st_dev, stat.st_ino)
                reset = self.identity != identity or stat.st_size < self.offset
                if reset:
                    self.identity = identity
                    self.offset = 0
                desired = max(self.offset, stat.st_size - LOG_BYTES)
                file.seek(desired)
                if desired > self.offset:
                    file.readline(LOG_BYTES)
                for _ in range(3000):
                    line = file.readline(8192)
                    if not line:
                        break
                    if not line.endswith(b"\n"):
                        if len(line) == 8192:
                            self.invalid += 1
                            self.offset = file.tell()
                            continue
                        break
                    self.offset = file.tell()
                    self.record(line, now, window)
            self.available = True
        except OSError:
            self.available = False

    def record(self, line, now, window):
        try:
            row = json.loads(line)
            stamp = float(row["timestamp_utc_epoch"])
            if not now - window < stamp <= now + 1:
                return
            request_id = row["request_id"]
            if row["edge_id"] != self.edge or not HEX.fullmatch(request_id) or not MEDIA.fullmatch(row["uri"]):
                raise ValueError("log fora do contrato")
            if request_id in self.seen:
                self.duplicates += 1
                return
            status, size, seconds = row["status"], row["body_bytes_sent"], row["request_time_s"]
            method, cache = row["method"], row.get("cache_status") or "unavailable"
            if (not isinstance(status, int) or not 100 <= status <= 599 or
                    not isinstance(size, int) or size < 0 or method not in ("GET", "HEAD", "POST") or
                    not isinstance(cache, str) or not math.isfinite(seconds) or not 0 <= seconds <= 900):
                raise ValueError("valor fora do contrato")
        except (ValueError, TypeError, KeyError):
            self.invalid += 1
            return
        self.seen[request_id] = stamp
        if status in (502, 503, 504) and method == "GET":
            self.delivery_failures[request_id] = (stamp, row["uri"])
        self.rows.append((stamp, method, status, size, cache, seconds))

    def snapshot(self, now, window):
        if not self.available:
            return None
        rows = [row for row in self.rows if now - window < row[0] <= now]
        states = {name: 0 for name in ("MISS", "HIT")}
        eligible = 0
        total_bytes = 0
        errors = 0
        for _, method, status, size, cache, _ in rows:
            total_bytes += size
            errors += status >= 400
            if method == "GET" and status == 200:
                states[cache] = states.get(cache, 0) + 1
                eligible += cache in CACHE_STATES
        return {"n": len(rows), "bytes": total_bytes, "bps": total_bytes * 8 / window,
                "media_rps": len(rows) / window, "errors": errors, "cache": states,
                "hit_ratio": states["HIT"] / eligible if eligible else None, "eligible": eligible,
                "last_age_s": None if not rows else now - max(row[0] for row in rows),
                "duplicates": self.duplicates, "invalid": self.invalid,
                "mean_total_ms": None if not rows else sum(row[5] for row in rows) * 1000 / len(rows)}


def inspect_edge(which, normal_wan=False):
    base = NODES[which]["internal"]
    process, _ = fetch(base + "/healthz", b"ok\n")
    delivery, _ = fetch(base + DIAGNOSTIC, None if normal_wan else PROBE_BODY)
    if normal_wan:
        delivery["kind"] = "origin-health-snapshot"
    _, body = fetch(base + ":8091/stub")
    match = STATUS.fullmatch(body.decode("ascii", errors="replace"))
    counters = tuple(map(int, match.groups())) if match else None
    return process, delivery, counters


def wan_normal():
    if not WAN:
        return False
    try:
        return not json.loads(PLATFORM.read_text())["wan_experiment"]
    except (OSError, ValueError, KeyError):
        return False


def selected_catalogue(normal_wan):
    if normal_wan:
        for node in NODES.values():
            found = catalogue(node["internal"] + "/_diag/catalog")
            if found is not None:
                return found
        return None
    return catalogue()


async def monitor(core):
    while True:
        start = time.monotonic()
        # Cada coleta tem timeout próprio. A finalização aguarda a onda corrente.
        normal_wan = wan_normal()
        readings = await asyncio.gather(*(asyncio.to_thread(inspect_edge, edge, normal_wan) for edge in NODES),
                                        asyncio.to_thread(selected_catalogue, normal_wan))
        now = time.monotonic()
        for edge, (process, delivery, counters) in zip(NODES, readings[:-1]):
            core.update_edge(edge, process, delivery, counters, now)
            core.logs[edge].read(time.time(), core.settings.window_s)
        if readings[-1] is not None:
            core.catalogue = readings[-1]
            core.catalogue_at = now
        core.expire(now)
        try:
            await asyncio.wait_for(core.stop.wait(), max(.05, core.settings.interval_s - (now - start)))
            return
        except TimeoutError:
            if core.stop.is_set():
                return
