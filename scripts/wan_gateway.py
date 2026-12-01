"""Saída HTTP(S) exclusiva do perfil WAN. O spool do navegador não monta este diretório."""
from hashlib import sha256
from http.client import HTTPSConnection, HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from queue import Empty, Queue
from urllib.parse import urlsplit
from uuid import uuid4
import ipaddress
import json
import math
import os
import re
import socket
import ssl
import sys
import threading
import time

MIB = 1024**2
ATTEMPTS, BUDGET, WINDOW, INTERVAL = 48, 120*MIB, 720, 2
WAN_DEFAULT = {"attempts": ATTEMPTS, "mib": BUDGET//MIB, "seconds": WINDOW}
WAN_MAX = {"attempts": 120, "mib": 240, "seconds": 1500}


def window_limits(values):
    if not isinstance(values, dict) or values.keys() != WAN_MAX.keys() or any(
        type(value) is not int or not (60 if key == "seconds" else 1) <= value <= WAN_MAX[key]
        for key, value in values.items()
    ):
        raise ValueError("Janela WAN fora dos limites exibidos.")
    return values


MAX_BODY, MARGIN = 16*MIB, 64*1024
MEDIA = re.compile(r"/videos/[a-f0-9]{32}/[a-f0-9]{32}/(?:(?:360p|480p|720p)/)?(?:index\.m3u8|master\.m3u8|segment[0-9]{5}\.ts)")
CATALOG = re.compile(r"/api/v1/catalog\?limit=20(?:&after=[a-f0-9]{32})?")
HEX = re.compile(r"[a-f0-9]{32}")
PEERS = {"10.229.44.3", "10.229.44.4", "10.229.44.6", "10.229.44.7", "10.229.44.8"}
PLAYER = "http://127.0.0.1:8090"
ROOT = Path("/wan")


def origin_host(value):
    url = urlsplit(value)
    if (not url.hostname or value != "https://" + url.hostname or len(url.hostname) > 253
            or not all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
                       for label in url.hostname.split(".")) or "." not in url.hostname):
        raise ValueError("Use somente a origem HTTPS autorizada, sem porta ou caminho.")
    return url.hostname


def atomic(path, data):
    tmp = path.with_suffix(".tmp")
    with tmp.open("w") as out:
        json.dump(data, out)
        out.flush()
        os.fsync(out.fileno())
    os.replace(tmp, path)
    fd = os.open(path.parent, os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def read(path):
    try:
        return json.loads(path.read_text())
    except FileNotFoundError:
        return None


class PublicHTTPS(HTTPSConnection):
    def __init__(self, host):
        super().__init__(host, timeout=4, context=ssl.create_default_context())
        self.resolver = None

    def remaining(self):
        seconds = self.deadline-time.monotonic()
        if seconds <= 0:
            raise TimeoutError("Prazo da tentativa WAN.")
        return seconds

    def resolve(self):
        if self.resolver and self.resolver.is_alive():
            raise TimeoutError("A resolução anterior ainda não terminou.")
        results = Queue(maxsize=1)

        def resolve_public_address():
            try:
                addresses = socket.getaddrinfo(self.host, self.port, socket.AF_INET, socket.SOCK_STREAM)
                results.put(addresses[0][4][0])
            except (OSError, IndexError):
                results.put(None)

        # Se o resolvedor do sistema permanecer bloqueado, nenhuma nova thread é criada.
        self.resolver = threading.Thread(target=resolve_public_address, daemon=True)
        self.resolver.start()
        try:
            ip = results.get(timeout=self.remaining())
        except Empty:
            raise TimeoutError("Prazo da resolução WAN.") from None
        if not ip or not ipaddress.ip_address(ip).is_global:
            raise OSError("DNS fora do perímetro público.")
        return ip

    def connect(self):
        ip = self.resolve()
        raw = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            self.attempt_socket = raw
            raw.settimeout(self.remaining())
            raw.connect((ip, self.port))
            connection = self._context.wrap_socket(raw, server_hostname=self.host, do_handshake_on_connect=False)
            self.attempt_socket = connection
            try:
                connection.settimeout(self.remaining())
                connection.do_handshake()
            except BaseException:
                connection.close()
                raise
            self.sock = connection
        except BaseException:
            raw.close()
            raise

    def interrupt(self):
        conn = self.sock or self.attempt_socket
        if conn:
            try:
                conn.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass


class Ledger:
    def __init__(self, root):
        self.root = root
        self.boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
        self.state = read(root/"meter.json")
        self.interrupted = self.state["id"] if self.state and self.state.get("pending") else None
        self.last = None
        self.release = threading.Lock()
        self.cache = {}

    def status(self):
        lease = read(self.root/"lease.json")
        if not lease:
            return None
        try:
            limits = window_limits(lease.get("limits", WAN_DEFAULT))
            if not math.isclose(lease["deadline"]-lease["opened"], limits["seconds"], rel_tol=0, abs_tol=1e-6):
                return None
        except (ValueError, KeyError, TypeError):
            return None
        wall, mono = time.time(), time.monotonic()
        if not lease["opened"] <= wall < lease["deadline"]:
            return None
        token = lease["id"]
        if self.state is None or self.state["id"] != token:
            self.state = dict(id=token, attempts=0, bytes=0, failures=0, next=0, pending=False,
                              deadline=mono+(lease["deadline"]-wall), boot=self.boot, limits=limits)
            atomic(self.root/"meter.json", self.state)
        state = self.state
        if (token == self.interrupted or state["boot"] != self.boot or mono >= state["deadline"]
                or state["failures"] >= 2 or state.get("limits", WAN_DEFAULT) != limits):
            return None
        return state

    def sealed(self):
        return (self.root/"sealed.json").is_file()

    def quick_ceiling(self, state, run):
        active = read(self.root/"quick-active.json")
        if not active or active["run_id"] != run or time.time() >= active["expires"]:
            return None
        return min(state["limits"]["attempts"], active["attempts"]), min(state["limits"]["mib"], active["mib"]) * MIB

    def admit(self, *, quick=False):
        if self.sealed():
            return None
        state = self.status()
        if not state:
            return None
        active = read(self.root/"quick-active.json") if quick else None
        if quick and not active:
            return None
        pause = state["next"]-time.monotonic()
        if pause > 0:
            time.sleep(pause)
        limits = state.get("limits", WAN_DEFAULT)
        if (self.sealed() or self.status() is not state or state["attempts"] >= limits["attempts"]
                or state["deadline"]-time.monotonic() < 4):
            return None
        ceilings = self.quick_ceiling(state, active["run_id"]) if quick else (limits["attempts"], limits["mib"]*MIB)
        if not ceilings or state["attempts"] >= ceilings[0]:
            return None
        available = min(MAX_BODY, ceilings[1]-state["bytes"]-MARGIN)
        if available <= 0:
            return None
        state["pending"] = True
        state["attempts"] += 1
        state["bytes"] += available + MARGIN
        state["next"] = time.monotonic()+INTERVAL
        atomic(self.root/"meter.json", state)
        return available

    def finish(self, reserved, size, status):
        self.state["pending"] = False
        self.state["next"] = time.monotonic() + INTERVAL
        # Em falha conserva a reserva, incluindo possíveis bytes em buffers TCP.
        if status in (200, 206, 304, 404):
            self.state["bytes"] -= reserved-size
        if status >= 500:
            self.state["failures"] += 1
        elif status in (200, 206, 304):
            self.state["failures"] = 0
            self.last = (time.monotonic(), status)
        if status == 429:
            self.state["failures"] = 2
        atomic(self.root/"meter.json", self.state)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "MiniCDN-WAN"
    sys_version = ""

    def setup(self):
        super().setup()
        self.connection.settimeout(12)

    def log_message(self, *_args):
        pass

    def reply(self, status, body=b"", *, size=None, headers=(), request_id=None):
        self.send_response(status)
        for key, value in headers:
            self.send_header(key, value)
        self.send_header("Content-Length", str(len(body) if size is None else size))
        self.send_header("Access-Control-Allow-Origin", PLAYER)
        self.send_header("Timing-Allow-Origin", PLAYER)
        self.send_header("Access-Control-Expose-Headers", "X-Request-ID, ETag, Content-Range, Accept-Ranges")
        self.send_header("Vary", "Origin")
        if request_id:
            self.send_header("X-Request-ID", request_id)
        self.end_headers()
        if self.command == "GET" and body:
            self.wfile.write(body)

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        peer = self.client_address[0]
        if peer not in PEERS or any(self.headers.get(k) for k in ("Authorization", "Cookie", "Transfer-Encoding", "Content-Length")):
            return self.reply(403)
        quick = self.headers.get("X-MiniCDN-Quick") == "1"
        if quick and not peer_is_edge(peer):
            return self.reply(403)
        ledger = self.server.ledger
        path = self.path
        arrived = time.monotonic()
        if path == "/_diag/sealed":
            # Confirma que a última transferência admitida deixou a seção exclusiva.
            if not ledger.release.acquire(timeout=8):
                return self.reply(503)
            try:
                if not ledger.sealed():
                    return self.reply(409)
                self.server.upstream.close()
                return self.reply(200, b"sealed\n")
            finally:
                ledger.release.release()
        if path == "/healthz":
            return self.reply(200, b"ok\n")
        if path == "/_diag/media":
            # Sonda somente local. Estado WAN recente vem de tráfego real ao Origin.
            fresh = ledger.last and time.monotonic()-ledger.last[0] < 180
            return self.reply(200, b"mini-cdn-diagnostic-v1\n") if fresh else self.reply(503)
        catalog = CATALOG.fullmatch(path)
        if not (catalog or MEDIA.fullmatch(path)):
            return self.reply(404)
        def cached_catalog(max_age):
            cached = ledger.cache.get(path) if catalog and self.command == "GET" else None
            if cached and time.monotonic() - cached[0] <= max_age:
                self.reply(200, cached[1], headers=(("Content-Type", "application/json"), ("Cache-Control", "no-store")))
                return True
            return False

        # O Controller lê somente snapshots, inclusive enquanto a saída WAN está ocupada.
        if catalog and peer == "10.229.44.7":
            if not cached_catalog(180):
                self.reply(503)
            return
        if not ledger.release.acquire(timeout=8):
            return self.reply(503)
        try:
            if cached_catalog(60):
                return
            reserved = ledger.admit(quick=quick)
            if reserved is None:
                return self.reply(412 if ledger.sealed() else 429)
            self.forward(reserved, catalog, time.monotonic()-arrived)
        finally:
            ledger.release.release()

    def forward(self, reserved, catalog, administrative_wait_s):
        upstream = self.server.upstream
        request_id = uuid4().hex
        related = self.headers.get("X-Request-ID", "")
        sent, status, tcp_status = 0, 502, None
        started = time.monotonic()
        wan_headers_s = None
        headers_sent = False
        digest = sha256()
        admitted = time.time()
        upstream.deadline = time.monotonic() + 4
        upstream.attempt_socket = upstream.sock
        watchdog = threading.Timer(4, upstream.interrupt)
        watchdog.start()
        try:
            headers = {"Accept-Encoding": "identity"}
            for key in ("Range", "If-Range", "If-None-Match", "If-Modified-Since", "If-Match", "If-Unmodified-Since"):
                if value := self.headers.get(key):
                    if len(value) > 256:
                        raise ValueError("Cabeçalho fora do contrato.")
                    headers[key] = value
            upstream.request(self.command, self.path, headers=headers)
            upstream.attempt_socket = upstream.sock
            response = upstream.getresponse()
            tcp_status = response.status
            wan_headers_s = time.monotonic() - started
            if response.status not in (200, 206, 304, 404) or response.getheader("Content-Encoding", "identity") != "identity":
                if response.status == 429:
                    status = 429
                raise ValueError("Resposta fora do contrato.")
            length = response.getheader("Content-Length")
            no_body = self.command == "HEAD" or response.status == 304
            if length is None and (catalog or response.status == 404):
                # Catálogo dinâmico pode usar framing chunked. Leia somente um limite fixo.
                data = b"" if no_body else response.read(min(reserved, 65536)+1)
                if len(data) > min(reserved, 65536):
                    raise ValueError("Corpo fora do limite.")
                count = len(data)
            else:
                data = None
                if length is None and response.status != 304:
                    raise ValueError("Tamanho de mídia ausente.")
                count = int(length or 0)
            if count < 0 or (not no_body and (count > reserved or catalog and count > 65536)):
                raise ValueError("Corpo fora do limite.")
            allow = ("Content-Type", "ETag", "Last-Modified", "Content-Range", "Accept-Ranges", "Vary")
            downstream = [(k, v) for k in allow if (v := response.getheader(k)) is not None]
            if self.client_address[0] in {"10.229.44.3", "10.229.44.4"} and (cache := response.getheader("Cache-Control")):
                downstream.append(("Cache-Control", cache))
            else:
                downstream.append(("Cache-Control", "no-store"))
            if catalog and not no_body and response.status == 200:
                data = response.read(count) if data is None else data
                if len(data) != count:
                    raise ValueError("Catálogo truncado.")
                if len(self.server.ledger.cache) >= 32:
                    self.server.ledger.cache.clear()
                self.server.ledger.cache[self.path] = (time.monotonic(), data)
            headers_sent = True
            self.reply(response.status, size=count if response.status != 304 else 0, headers=downstream, request_id=request_id)
            if not no_body:
                while sent < count:
                    block = data[sent:sent+65536] if data is not None else response.read(min(65536, count-sent))
                    if not block:
                        raise ValueError("Resposta truncada.")
                    self.wfile.write(block)
                    sent += len(block)
                    digest.update(block)
            status = response.status
            if not count or no_body:
                response.read()
        except (OSError, HTTPException, ValueError):
            upstream.close()
            if not headers_sent:
                self.reply(status)
            self.close_connection = True
        finally:
            watchdog.cancel()
            watchdog.join()
            upstream.attempt_socket = None
            self.server.ledger.finish(reserved, sent, status)
            print(json.dumps(dict(timestamp_utc_epoch=time.time(), admitted_utc_epoch=admitted, uri=self.path.split("?")[0], method=self.command,
                                  status=status, upstream_http_status=tcp_status, request_id=request_id,
                                  administrative_wait_s=administrative_wait_s, wan_headers_s=wan_headers_s,
                                  via_edge_request_id=related if HEX.fullmatch(related) and peer_is_edge(self.client_address[0]) else None,
                                  body_bytes_sent=sent, sha256=digest.hexdigest() if status == 200 and sent else None,
                                  trust="local-https-gateway")), flush=True)


def peer_is_edge(peer):
    return peer in {"10.229.44.3", "10.229.44.4"}


class Server(ThreadingHTTPServer):
    # Limita inclusive conexões ociosas locais. A saída HTTPS tem uma conexão.
    slots = threading.BoundedSemaphore(16)

    def process_request(self, request, address):
        if not self.slots.acquire(blocking=False):
            return self.shutdown_request(request)
        try:
            super().process_request(request, address)
        except BaseException:
            self.slots.release()
            raise

    def handle_error(self, request, address):
        if not isinstance(sys.exc_info()[1], (BrokenPipeError, ConnectionResetError)):
            super().handle_error(request, address)

    def process_request_thread(self, *args):
        try:
            super().process_request_thread(*args)
        finally:
            self.slots.release()


if __name__ == "__main__":
    server = Server(("10.229.44.2", 80), Handler)
    server.ledger = Ledger(ROOT)
    server.upstream = PublicHTTPS(origin_host(os.environ["WAN_ORIGIN"]))
    server.serve_forever()
