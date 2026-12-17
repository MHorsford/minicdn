"""Origin descartável para testes funcionais do Edge."""
import hashlib
import json
import re
import ssl
import threading
import time
from email.utils import formatdate
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

WORK = Path("/fixture")
MEDIA = re.compile(r"/videos/[a-f0-9]{32}/([a-f0-9]{32})/(index\.m3u8|segment[0-9]{5}\.ts)")
LAST_MODIFIED = formatdate(1_700_000_000, usegmt=True)
LOG_LOCK = threading.Lock()


class Fixture(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        if self.path == "/healthz":
            self.reply(200, b"ok\n", {"Cache-Control": "no-store"})
            return
        cors = {"Access-Control-Allow-Origin": "http://example.invalid", "Vary": "Origin"}
        if self.path in ("/hls.min.js", "/player-test.html"):
            p = WORK / self.path[1:]
            if p.is_file():
                kind = "text/html" if p.suffix == ".html" else "application/javascript"
                self.reply(200, p.read_bytes(), {"Content-Type": kind})
                return
        match = MEDIA.fullmatch(self.path)
        if not match:
            self.reply(404, b"", {"Cache-Control": "no-store"})
            return
        opts = json.loads((WORK / "state.json").read_text()).get(match[1], {})
        if opts.get("delay"):
            time.sleep(opts["delay"])
        if opts.get("unavailable"):
            self.reply(503, b"", {"Cache-Control": "no-store", **cors}, log=True)
            return
        obj = WORK / "media" / match[2]
        if opts.get("missing") or not obj.is_file():
            # Mesmo com max-age incorreto para um erro, um Edge não deve guardar 404.
            self.reply(404, b"", {"Cache-Control": "public, max-age=120", **cors}, log=True)
            return
        body = obj.read_bytes()
        tag = '"' + hashlib.sha256(body).hexdigest()[:24] + '"'
        headers = {
            "ETag": tag,
            "Last-Modified": LAST_MODIFIED,
            "Content-Type": "application/vnd.apple.mpegurl" if obj.suffix == ".m3u8" else "video/mp2t",
            "Cache-Control": opts.get("cache_control", f"public, max-age={opts.get('ttl', 3600)}"),
            "Accept-Ranges": "bytes",
            **cors,
        }
        if self.headers.get("If-None-Match") == tag or (
                "If-None-Match" not in self.headers and self.headers.get("If-Modified-Since") == LAST_MODIFIED):
            self.reply(304, b"", headers, log=True)
            return
        if interval := self.headers.get("Range"):
            if self.headers.get("If-Range") not in (None, tag, LAST_MODIFIED):
                self.reply(200, body, headers, log=True)
                return
            requested = re.fullmatch(r"bytes=(\d+)-(\d*)", interval)
            start = int(requested[1]) if requested else len(body)
            end = min(int(requested[2]), len(body)-1) if requested and requested[2] else len(body)-1
            if start >= len(body) or end < start:
                self.reply(416, b"", {**headers, "Content-Range": f"bytes */{len(body)}"}, log=True)
                return
            self.reply(206, body[start:end+1], {**headers, "Content-Range": f"bytes {start}-{end}/{len(body)}"}, log=True)
            return
        self.reply(200, body, headers, log=True)

    def reply(self, status, body, headers, log=False):
        if log:
            item = {"method": self.command, "uri": self.path, "status": status,
                    "request_id": self.headers.get("X-Request-ID"),
                    "origin": self.headers.get("Origin"),
                    "payload_bytes": len(body) if self.command == "GET" else 0}
            with LOG_LOCK, (WORK / "requests.jsonl").open("a") as f:
                f.write(json.dumps(item) + "\n")
        self.send_response(status)
        for key, value in headers.items():
            self.send_header(key, value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if body and self.command == "GET":
            self.wfile.write(body)


def main():
    http = ThreadingHTTPServer(("0.0.0.0", 9000), Fixture)
    tls = ThreadingHTTPServer(("0.0.0.0", 9443), Fixture)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(WORK / "tls.crt", WORK / "tls.key")
    tls.socket = context.wrap_socket(tls.socket, server_side=True)
    threading.Thread(target=tls.serve_forever, daemon=True).start()
    http.serve_forever()


if __name__ == "__main__":
    main()
