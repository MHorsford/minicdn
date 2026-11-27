"""Verificação funcional dos Edges com Compose e Origin descartável.

Execute em Debian WSL2, na raiz, com Docker local, FFmpeg e OpenSSL.
Use um diretório de evidência novo. As portas de laboratório são 38080–38083.
"""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from threading import Barrier
import time
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


ROOT = Path(__file__).resolve().parents[1]
LAB_HOST = "http://127.0.0.1"
BASE_PORT = int(os.environ.get("MINICDN_EDGE_TEST_PORT_BASE", "38080"))
assert 1024 <= BASE_PORT <= 65532
DIRECT, EDGE1, EDGE2, DISABLED = (f"{LAB_HOST}:{BASE_PORT+i}" for i in range(4))
MEDIA_PATH = r"/videos/[a-f0-9]{32}/[a-f0-9]{32}/index\.m3u8"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


HTTP = build_opener(NoRedirect())


def request(url, code, cache=None, *, method="GET", headers=None):
    try:
        response = HTTP.open(Request(url, method=method, headers=headers or {}), timeout=25)
    except HTTPError as error:
        response = error
    with response:
        expected = code if isinstance(code, tuple) else (code,)
        assert response.code in expected, (urlsplit(url).hostname, response.code, code)
        if cache:
            assert response.headers.get("X-Cache-Status") == cache, (
                urlsplit(url).port, response.headers.get("X-Cache-Status"), cache)
        return response.read(), response.headers


def sha(body):
    return hashlib.sha256(body).hexdigest()


def subjects(manifest):
    lines = manifest.decode().splitlines()
    assert lines[0] == "#EXTM3U" and "#EXT-X-ENDLIST" in lines
    segments = [line for line in lines if line and not line.startswith("#")]
    assert segments and all(re.fullmatch(r"segment[0-9]{5}\.ts", name) for name in segments)
    return segments


def fixture_version(label):
    return f"{ord(label) - ord('a'):x}" * 32


def path(label="b", obj="index.m3u8"):
    return f"/videos/{'a'*32}/{fixture_version(label)}/{obj}"


class Compose:
    def __init__(self, workspace, suffix, settings, fixture=False):
        self.project = f"minicdn-e3-{workspace.name}-{suffix}".lower()
        assert re.fullmatch(r"[a-z0-9][a-z0-9_-]+", self.project)
        self.env_path = workspace / f"{suffix}.env"
        self.files = ["-f", "compose.edges.yml"]
        self.settings = settings.copy()
        if fixture:
            self.files += ["-f", "tests/compose.edges-test.yml"]

    def run(self, *args, capture=False):
        self.env_path.write_text("".join(f"{k}={v}\n" for k, v in self.settings.items()))
        cmd = ["docker", "compose", "-p", self.project, *self.files,
               "--env-file", str(self.env_path), *args]
        return subprocess.run(cmd, cwd=ROOT, text=True, check=True,
                              capture_output=capture).stdout


def fixture_files(work):
    (work / "media").mkdir()
    shutil.copyfile(ROOT / "tests/edge_fixture.py", work / "edge_fixture.py")
    (work / "state.json").write_text("{}")
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin",
                    "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=24", "-t", "8",
                    "-threads", "1", "-c:v", "libx264", "-preset", "ultrafast",
                    "-g", "48", "-sc_threshold", "0", "-f", "hls", "-hls_time", "2",
                    "-hls_playlist_type", "vod", "-hls_segment_filename",
                    str(work / "media/segment%05d.ts"), str(work / "media/index.m3u8")], check=True)
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
                    "-days", "3", "-subj", "/CN=Edge test CA", "-keyout", str(work / "ca.key"),
                    "-out", str(work / "ca.crt")], check=True, capture_output=True)
    subprocess.run(["openssl", "req", "-new", "-newkey", "rsa:2048", "-nodes",
                    "-subj", "/CN=fixture", "-keyout", str(work / "tls.key"),
                    "-out", str(work / "tls.csr")], check=True, capture_output=True)
    ext = work / "tls.ext"
    ext.write_text("subjectAltName=DNS:fixture\nextendedKeyUsage=serverAuth\n")
    subprocess.run(["openssl", "x509", "-req", "-in", str(work / "tls.csr"),
                    "-CA", str(work / "ca.crt"), "-CAkey", str(work / "ca.key"),
                    "-CAcreateserial", "-days", "3", "-extfile", str(ext),
                    "-out", str(work / "tls.crt")], check=True, capture_output=True)


def local(args):
    work = args.evidence / "fixture"
    work.mkdir()
    fixture_files(work)
    lab = Compose(args.evidence, "lab", {
        "EDGE_UPSTREAM": "http://fixture:9000", "EDGE_PLAYER_ORIGIN": DIRECT,
        "EDGE1_PORT": BASE_PORT + 1, "EDGE2_PORT": BASE_PORT + 2,
        "FIXTURE_DIR": work, "FIXTURE_PORT": BASE_PORT}, fixture=True)
    off = Compose(args.evidence, "off", {**lab.settings,
        "EDGE_UPSTREAM": "http://fixture:9000", "EDGE_CACHE_MODE": "disabled",
        "EDGE1_PORT": BASE_PORT + 3})
    off.files += ["-f", str(args.evidence / "fixture-network.yml")]
    (args.evidence / "fixture-network.yml").write_text(
        f"networks:\n  default:\n    external: true\n    name: {lab.project}_default\n")
    event_file = work / "requests.jsonl"

    def state(**opts):
        temporary = work / "state.new"
        temporary.write_text(json.dumps({fixture_version(label): row for label, row in opts.items()}))
        temporary.replace(work / "state.json")

    def events(p):
        return [entry for line in event_file.read_text().splitlines()
                if (entry := json.loads(line))["uri"] == p] if event_file.exists() else []

    try:
        lab.run("config", "--quiet")
        lab.run("up", "-d", "--wait", "--wait-timeout", "45")
        for name, edge, edge_id in (("edge1", EDGE1, "edge-01"), ("edge2", EDGE2, "edge-02")):
            lab.run("exec", "-T", name, "nginx", "-t")
            _, h = request(edge + "/healthz", 200)
            assert h["X-Edge-ID"] == edge_id and "X-Cache-Status" not in h
        off.run("up", "-d", "--wait", "edge1")

        base = path()
        playlist, _ = request(DIRECT + base, 200)
        names = ["index.m3u8", *subjects(playlist)]
        fingerprints = {}
        for obj in names:
            p = path(obj=obj)
            body, h = request(DIRECT + p, 200)
            fingerprints[obj] = {"sha256": sha(body), "bytes": len(body)}
            assert h["Content-Type"] == ("application/vnd.apple.mpegurl" if obj.endswith("m3u8") else "video/mp2t")
            count = len(events(p))
            first, headers = request(EDGE1 + p, 200, "MISS", headers={"X-Request-ID": "spoofed"})
            assert events(p)[-1]["request_id"] == headers["X-Request-ID"] != "spoofed"
            assert request(EDGE1 + p, 200, "HIT")[0] == first == body and len(events(p)) == count + 1
            assert request(EDGE2 + p, 200, "MISS")[0] == body
            assert request(EDGE2 + p, 200, "HIT")[0] == body and len(events(p)) == count + 2
        (args.evidence / "corpus.json").write_text(json.dumps(fingerprints, indent=2) + "\n")
        print(f"A02/A03/A04 E02/E03/E04: MISS→HIT em cada Edge; {len(names)} objetos com SHA iguais.", flush=True)

        n = len(events(base))
        for _ in range(2):
            assert request(DISABLED + base, 200, "DISABLED")[0] == playlist
        assert len(events(base)) == n + 2
        print("A07/E05: DISABLED levou os dois GETs à fixture.", flush=True)
        lab.run("restart", "edge1")
        lab.run("up", "-d", "--wait", "edge1")
        request(EDGE1 + base, 200, "HIT")
        lab.run("up", "-d", "--force-recreate", "--wait", "edge1")
        request(EDGE1 + base, 200, "HIT")

        subprocess.run(["bash", "scripts/reset-edge-cache.sh", "edge1", str(lab.env_path), "--confirm"],
                       cwd=ROOT, check=True, env={**os.environ, "COMPOSE_PROJECT_NAME": lab.project})
        n = len(events(base))
        request(EDGE1 + base, 200, "MISS")
        request(EDGE2 + base, 200, "HIT")
        assert len(events(base)) == n + 1 and request(DIRECT + base, 200)[0] == playlist
        subprocess.run(["python3", "scripts/warm-edge.py", EDGE1 + base], cwd=ROOT, check=True)
        request(EDGE1 + path(obj=names[-1]), 200, "HIT")
        print("A05/A06: restart, recreate, reset isolado, fixture preservada e warm-up validado.", flush=True)

        seg = path("c", names[1])
        full, h = request(DIRECT + seg, 200)
        assert request(EDGE1 + seg, 206, "BYPASS", headers={"Range": "bytes=0-187"})[0] == full[:188]
        request(EDGE1 + seg, 416, "BYPASS", headers={"Range": "bytes=999999999-"})
        assert request(EDGE1 + seg, 200, "MISS")[0] == full
        assert request(EDGE1 + seg, 200, "HIT", method="HEAD")[0] == b""
        request(EDGE1 + seg, 304, "BYPASS", headers={"If-None-Match": h["ETag"]})
        request(EDGE1 + seg, 304, "BYPASS", headers={"If-Modified-Since": h["Last-Modified"]})
        request(EDGE1 + seg, 200, "BYPASS", headers={"Cache-Control": "no-cache"})
        assert request(EDGE1 + seg, 200, "HIT")[0] == full
        for status, extra in ((404, "/api/media"), (404, "/var/cache/nginx/hls"), (400, base + "?x=1")):
            request(EDGE1 + extra, status)
        request(EDGE1 + base, 405, method="POST")
        request(EDGE1 + base, 400, headers={"Authorization": "Basic synthetic"})
        request(EDGE1 + base, 400, headers={"Cookie": "synthetic=1"})
        for browser_origin, expected in ((DIRECT, DIRECT), ("https://example.invalid", None), (None, None)):
            headers = {"Origin": browser_origin} if browser_origin else {}
            body, returned = request(EDGE1 + seg, 200, headers=headers)
            assert body == full and returned.get_all("Access-Control-Allow-Origin", []) == (
                [expected] if expected else [])
            assert returned.get_all("Vary") == ["Origin"] and "X-Cache-Status" in returned["Access-Control-Expose-Headers"]
            assert events(seg)[-1]["origin"] is None
        print("A11/A12: Range 206/416, HEAD, condicionais 304, integridade, fronteiras e CORS.", flush=True)

        state(d={"ttl": 2}, e={"ttl": 2}, f={"missing": True}, g={"cache_control": "no-store"})
        n = len(events(path("f")))
        for _ in range(2):
            request(EDGE1 + path("f"), 404, "MISS")
            request(EDGE1 + path("g"), 200, "MISS")
        assert len(events(path("f"))) == n + 2
        request(EDGE1 + path("d"), 200, "MISS")
        request(EDGE1 + path("e"), 200, "MISS")
        state(d={"ttl": 2}, e={"missing": True}, f={"missing": True})
        request(EDGE1 + path("e"), 200, "HIT")
        request(EDGE2 + path("e"), 404, "MISS")
        time.sleep(3.2)
        request(EDGE1 + path("e"), 404, "EXPIRED")
        request(EDGE1 + path("d"), 200, "REVALIDATED")
        assert [r["status"] for r in events(path("d"))] == [200, 304]
        print("A09/A11 E06: Origin 304 e revalidação 200; DELETE fixture HIT→404; 404 e no-store não gravados.", flush=True)

        def parallel(edge, p):
            start = Barrier(10)
            def invoke(_):
                start.wait(timeout=5)
                response, h = request(edge + p, 200)
                assert response == full
                return h["X-Cache-Status"]
            with ThreadPoolExecutor(max_workers=10) as pool:
                return dict(Counter(pool.map(invoke, range(10))))

        cold = path("h", names[1])
        state(h={"delay": 0.65})
        started = time.monotonic()
        lock_on = parallel(EDGE1, cold)
        elapsed_on = time.monotonic() - started
        count_on = len(events(cold))
        lab.settings["EDGE_CACHE_LOCK"] = "off"
        lab.run("up", "-d", "--wait", "edge2")
        started = time.monotonic()
        lock_off = parallel(EDGE2, cold)
        elapsed_off = time.monotonic() - started
        matching = events(cold)
        count_off = len(matching) - count_on
        lock_record = {
            label: {"states": states, "elapsed_s": round(elapsed, 3),
                    "upstream_gets": len(rows), "upstream_payload_bytes": sum(r["payload_bytes"] for r in rows)}
            for label, states, elapsed, rows in (
                ("on", lock_on, elapsed_on, matching[:count_on]),
                ("off", lock_off, elapsed_off, matching[count_on:]))}
        (args.evidence / "lock.json").write_text(json.dumps(lock_record, indent=2) + "\n")
        assert count_on == 1 and count_off > count_on
        print(f"A08: lock on {count_on} {lock_on}; off {count_off} {lock_off}.", flush=True)
        lab.settings["EDGE_CACHE_LOCK"] = "on"
        lab.settings["EDGE_CACHE_STALE"] = "resilient"
        lab.run("up", "-d", "--wait", "edge2")
        state(i={"ttl": 2}, j={"ttl": 3600}, k={"ttl": 2})
        for edge in (EDGE1, EDGE2):
            request(edge + path("i"), 200, "MISS")
            request(edge + path("j"), 200, "MISS")
        request(EDGE2 + path("k"), 200, "MISS")
        time.sleep(3.2)
        state(i={"ttl": 2}, j={"ttl": 3600}, k={"missing": True})
        request(EDGE2 + path("k"), 404, "EXPIRED")
        state(i={"unavailable": True}, j={"ttl": 3600}, l={"unavailable": True})
        request(EDGE1 + path("i"), 503, "EXPIRED")
        request(EDGE2 + path("i"), 200, "STALE")
        for edge in (EDGE1, EDGE2):
            request(edge + path("l"), 503, "MISS")

        lab.run("stop", "fixture")
        for edge in (EDGE1, EDGE2):
            request(edge + "/healthz", 200)
            request(edge + path("j"), 200, "HIT")
            request(edge + path("l"), (502, 504), "MISS")
        state()
        lab.run("start", "fixture")
        for _ in range(10):
            try:
                request(DIRECT + "/healthz", 200)
                break
            except OSError:
                time.sleep(0.5)
        for attempt in range(8):
            try:
                request(EDGE1 + path("l"), 200, "MISS")
                break
            except AssertionError:
                if attempt == 7:
                    raise
                time.sleep(4.0)
        print("A10: 503 no estrito, STALE no resiliente; parada preserva HIT fresco, frio falha (502/504), recuperação confirmada.", flush=True)

        original = lab.settings["EDGE_UPSTREAM"]
        lab.settings["EDGE_UPSTREAM"] = "https://fixture:9443"
        lab.run("up", "-d", "--wait", "edge1")
        request(EDGE1 + base, 502, "MISS")
        override = args.evidence / "fixture-ca.yml"
        override.write_text(f"services:\n  edge1:\n    volumes:\n      - {work / 'ca.crt'}:/etc/ssl/certs/ca-certificates.crt:ro\n")
        lab.files += ["-f", str(override)]
        lab.run("up", "-d", "--wait", "edge1")
        assert request(EDGE1 + base, 200, "MISS")[0] == playlist
        lab.settings["EDGE_UPSTREAM"] = "https://wrong-fixture:9443"
        lab.run("up", "-d", "--wait", "edge1")
        request(EDGE1 + base, 502, "MISS")
        lab.files[-2:] = []
        lab.settings["EDGE_UPSTREAM"] = original
        lab.run("up", "-d", "--wait", "edge1")
        assert request(EDGE1 + base, 200, "HIT")[0] == playlist
        print("A12: CA não confiável 502, cadeia confiável 200, hostname errado 502; namespaces distintos.", flush=True)

        for edge in ("edge1", "edge2"):
            ctr = lab.run("ps", "-q", edge, capture=True).strip()
            info = json.loads(subprocess.check_output(["docker", "inspect", ctr], text=True))[0]
            cfg = info["HostConfig"]
            assert cfg["NanoCpus"] == 500_000_000 and cfg["Memory"] == 134_217_728 and cfg["PidsLimit"] == 32
            assert cfg["LogConfig"]["Type"] == "local" and cfg["LogConfig"]["Config"] == {
                "max-file": "3", "max-size": "10m"}
            assert info["NetworkSettings"]["Ports"]["80/tcp"][0]["HostIp"] == "127.0.0.1"
        print("A14: recursos e rotação conferidos no runtime.", flush=True)
        if args.hls_js:
            shutil.copyfile(args.hls_js, work / "hls.min.js")
            (work / "player-test.html").write_text('<video controls muted></video><script src="/hls.min.js"></script>')
            print(f"Browser: {DIRECT} {DIRECT+base} {DISABLED+base} {EDGE1+base} {EDGE2+base}", flush=True)
        if args.leave_running:
            print("Laboratório mantido para ensaio de navegador.", flush=True)
    finally:
        # Os logs de erro são omitidos: os eventos JSON guardam somente os campos do contrato.
        for project, prefix in ((lab, "lab"), (off, "disabled")):
            choices = ["edge1", "edge2"] if project is lab else ["edge1"]
            logs = project.run("logs", "--no-color", "--no-log-prefix", *choices, capture=True)
            entries = [json.loads(line) for line in logs.splitlines() if line.startswith("{")]
            (args.evidence / f"{prefix}-edge.jsonl").write_text(
                "".join(json.dumps(entry) + "\n" for entry in entries))
        if not args.leave_running:
            off.run("stop", "edge1")
            lab.run("stop")


def remote(args):
    parsed = urlsplit(args.remote_manifest)
    assert parsed.scheme == "https" and parsed.netloc and parsed.hostname == parsed.netloc
    assert re.fullmatch(MEDIA_PATH, parsed.path) and not parsed.query and not parsed.fragment
    root = f"https://{parsed.netloc}"
    edge1, edge2 = (f"{LAB_HOST}:{port}" for port in (38181, 38182))
    remote_edges = Compose(args.evidence, "https", {"EDGE_UPSTREAM": root,
                           "EDGE1_PORT": 38181, "EDGE2_PORT": 38182})
    try:
        remote_edges.run("up", "-d", "--wait")
        body, h = request(args.remote_manifest, 200)
        assert len(subjects(body)) <= 8, "Use um corpus remoto de até oito segmentos"
        assert "max-age=" in h["Cache-Control"]
        cache_policy = h["Cache-Control"]
        assert request(args.remote_manifest, 200, method="HEAD")[0] == b""
        print(f"Origin HTTPS válido. Cache-Control: {cache_policy}.", flush=True)
        fingerprints = {}
        for obj in ["index.m3u8", *subjects(body)]:
            p = parsed.path.rsplit("/", 1)[0] + "/" + obj
            direct = body if obj == "index.m3u8" else request(root + p, 200)[0]
            time.sleep(0.3)
            via = request(edge1 + p, 200, "MISS")[0]
            assert sha(direct) == sha(via)
            assert request(edge1 + p, 200, "HIT")[0] == via
            fingerprints[obj] = {"bytes": len(direct), "sha256": sha(direct)}
        p = parsed.path.rsplit("/", 1)[0] + "/" + subjects(body)[0]
        first, _ = request(edge2 + p, 200, "MISS")
        assert sha(first) == fingerprints[subjects(body)[0]]["sha256"]
        assert request(edge2 + p, 200, "HIT")[0] == first
        remote_edges.settings["EDGE_CACHE_MODE"] = "disabled"
        remote_edges.run("up", "-d", "--wait", "edge2")
        for _ in range(2):
            time.sleep(0.3)
            assert request(edge2 + p, 200, "DISABLED")[0] == first
        (args.evidence / "https-corpus.json").write_text(json.dumps(fingerprints, indent=2) + "\n")
        print(f"A01/E08: {len(fingerprints)} hashes iguais; MISS→HIT, Edge 2 independente, DISABLED duas vezes.", flush=True)
        for service in ("edge1", "edge2"):
            logs = remote_edges.run("logs", "--no-color", "--no-log-prefix", service, capture=True)
            counts = Counter()
            for line in logs.splitlines():
                if line.startswith("{"):
                    event = json.loads(line)
                    counts[(event["cache_status"], event["upstream_status"])] += 1
            print(service, sorted(counts.items()), flush=True)
    finally:
        remote_edges.run("stop")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence", type=Path, help="diretório temporário novo")
    parser.add_argument("--hls-js", type=Path)
    parser.add_argument("--leave-running", action="store_true")
    parser.add_argument("--remote-manifest", help="manifesto HTTPS explicitamente autorizado")
    args = parser.parse_args()
    args.evidence = args.evidence.resolve()
    args.evidence.mkdir()
    if args.remote_manifest:
        remote(args)
    else:
        local(args)


if __name__ == "__main__":
    main()
