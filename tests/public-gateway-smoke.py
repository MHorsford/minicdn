"""NGINX integration smoke: local stubs only, never the real Origin or Runner."""
import base64
import json
from pathlib import Path
import os
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import urllib.error
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "public"))
from gateway_config import public_config, nginx_config

URL = "https://demo.example.test"
HOST = "demo.example.test"
PORT = 18090
CONFIG = {"environment": "wan", "controller": True, "experiment": True,
          "catalog_origin": "https://127.0.0.1", "sources": [
              {"id": "origin", "url": "https://127.0.0.1"},
              {"id": "edge-01", "url": "http://127.0.0.1:47181"},
              {"id": "edge-02", "url": "http://127.0.0.1:47182"}]}
MEDIA = "/videos/" + "a"*32 + "/" + "b"*32 + "/720p/segment00001.ts"
AUTH = "Basic " + base64.b64encode(b"professor:test-password").decode()


class Handler(BaseHTTPRequestHandler):
    def handle_request(self):
        data = json.dumps({"port": self.server.server_port, "path": self.path,
                           "headers": dict(self.headers)}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    do_GET = do_POST = do_DELETE = handle_request

    def log_message(self, *args):
        pass


def req(path, method="GET", auth=True, extra=None):
    headers = {"Host": HOST, "X-MiniCDN-Control": "1"}
    if auth:
        headers["Authorization"] = AUTH
    headers.update(extra or {})
    request = urllib.request.Request(f"http://127.0.0.1:{PORT}" + path, headers=headers,
                                     method=method, data=b"{}" if method == "POST" else None)
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=3) as response:
            return response.status, json.load(response)
    except urllib.error.HTTPError as error:
        return error.code, None


def smoke(lab):
    with tempfile.TemporaryDirectory(prefix="minicdn-test-") as td:
        root = Path(td)
        hashed = subprocess.check_output(["openssl", "passwd", "-6", "test-password"], text=True).strip()
        (root / "htpasswd").write_text("professor:" + hashed + "\n")
        (root / "config.json").write_text(json.dumps(public_config(CONFIG, URL, lab)))
        (root / "empty-runs.json").write_text('{"runs":[]}')
        (root / "nginx.conf").write_text(nginx_config(CONFIG, URL, 8090, PORT, lab, root))
        command = ["nginx", "-p", td + "/", "-c", str(root / "nginx.conf")]
        subprocess.run(command + ["-t"], check=True)
        proc = subprocess.Popen(command + ["-g", "daemon off;"])
        try:
            time.sleep(.35)
            assert req("/config.json", auth=False)[0] == (401 if lab else 200)
            status, out = req("/config.json")
            assert status == 200 and out["public_access"] and out["public_lab"] == lab
            assert req("/", extra={"Sec-Fetch-Site": "cross-site"})[0] == 200
            for edge, port in (("edge1", 47181), ("edge2", 47182)):
                target = "/__public/" + edge + MEDIA
                status, out = req(target)
                assert status == 200 and out["port"] == port and out["path"] == MEDIA
                assert "Authorization" not in out["headers"]
                assert out["headers"]["Origin"] == "http://127.0.0.1:8090"
                assert req(target, auth=False)[0] == (401 if lab else 200)
                assert req("/__public/" + edge + "/admin")[0] == 404
                assert req(target, method="POST")[0] == 403
            status, out = req("/api/edges", extra={"Origin": URL, "Sec-Fetch-Site": "same-origin"})
            assert status == 200
            assert out["headers"]["Host"] == "127.0.0.1:8090"
            assert out["headers"]["Origin"] == "http://127.0.0.1:8090"
            assert "Authorization" not in out["headers"]
            assert req("/api/observations", "POST", extra={"Origin": "https://attacker.example"})[0] == 403
            assert req("/api/observations", "POST", extra={"Sec-Fetch-Site": "cross-site"})[0] == 403
            assert req("/api/lab/commands", "POST")[0] == (200 if lab else 404)
            assert req("/api/lab/runs")[0] == 200
            assert req("/api/lab/runs/" + "a"*32)[0] == (200 if lab else 404)
            assert req("/__public/origin" + MEDIA)[0] == 403
            assert req("/__public/catalog/api/v1/catalog")[0] == 403
            assert req("/__public/catalog/videos/" + "a"*32 + "/" + "b"*32 + "/cover.jpg?v=1234")[0] == 403
            assert req("/__public/experiment-origin" + MEDIA)[1]["port"] == 47080
            assert req("/__public/experiment-catalog/api/v1/catalog?limit=20")[1]["path"] == "/api/v1/catalog?limit=20"
            assert req("/api/unknown")[0] == 404
            print("PASS: public_lab =", lab)
        finally:
            proc.terminate()
            proc.wait(timeout=5)


def main():
    if os.geteuid() == 0:
        raise SystemExit("Execute como usuário comum, sem sudo.")
    # Bind all required ports before starting the mock or NGINX; no real platform is contacted.
    servers = []
    try:
        for port in (8090, 47181, 47182, 47089, 47080):
            servers.append(ThreadingHTTPServer(("127.0.0.1", port), Handler))
        # Reserve and release the gateway port before the integration test.
        with ThreadingHTTPServer(("127.0.0.1", PORT), Handler):
            pass
    except OSError:
        for server in servers:
            server.server_close()
        raise SystemExit("Portas ocupadas. Encerre a plataforma antes do teste.")
    try:
        for server in servers:
            threading.Thread(target=server.serve_forever, daemon=True).start()
        smoke(False)
        smoke(True)
    finally:
        for server in servers:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    main()
