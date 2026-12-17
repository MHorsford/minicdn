
"""Catálogo sintético paginado e HLS gerado para a validação local da 04.3."""
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import re
from pathlib import Path
import subprocess
import sys
import threading
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

FIXTURE = Path(sys.argv[2])
PORTAL = "http://127.0.0.1:8090"


def generate():
    from app.adaptive import transcode_adaptive
    from app.transcoder import transcode

    long = len(sys.argv) > 4 and sys.argv[4] == "netem"
    duration, resolution = (64, "1280x720") if long else (8.4, "800x450")
    settings = SimpleNamespace(threads=1, process_timeout=180 if long else 60,
                               min_free=0, max_duration=70 if long else 30)
    source = FIXTURE / "source.mp4"
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin",
                    "-f", "lavfi", "-i", f"testsrc2=s={resolution}:r=30",
                    "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=44100",
                    "-t", str(duration), "-c:v", "libx264", "-threads:v", "1", "-preset", "ultrafast",
                    "-pix_fmt", "yuv420p", "-c:a", "aac", str(source)], check=True, timeout=90 if long else 30)
    rows = []
    for index, (mode, encode, profile) in enumerate([
        ("fixed", transcode, "360p"), ("adaptive", transcode_adaptive, "720p" if long else "480p"),
    ], start=1):
        mid = f"{index:032x}"
        ver = sys.argv[3] if len(sys.argv) > 3 else FIXTURE.name.split(".")[-1].encode().hex().ljust(32, "0")[:32]
        if not re.fullmatch(r"[a-f0-9]{32}", ver):
            raise ValueError("Versão sintética inválida.")
        path = f"/videos/{mid}/{ver}"
        stage = FIXTURE / "public" / path.lstrip("/")
        stage.mkdir(parents=True)
        meta = encode(source, stage, dict(profile=profile, segment_seconds=2), settings,
                      threading.Event(), lambda **_values: None)
        qualities = (json.loads(meta["variants_json"]) if mode == "adaptive" else [
            dict(profile=profile, width=meta["width"], height=meta["height"], average_bandwidth_bps=meta["bitrate"]),
        ])
        rows.append(dict(id=mid, title="Sintético " + mode, stream_type=mode, duration_seconds=meta["duration"],
                         segment_seconds=2, manifest_path=path + ("/master.m3u8" if mode == "adaptive" else "/index.m3u8"),
                         qualities=qualities))
    (FIXTURE / "catalog.json").write_text(json.dumps(rows))
    (FIXTURE / "catalog-state").write_text("ok")
    source.unlink()


class Catalog(BaseHTTPRequestHandler):
    def do_GET(self):
        url = urlsplit(self.path)
        state = (FIXTURE / "catalog-state").read_text().strip()
        if url.path != "/api/v1/catalog":
            self.send_error(404)
            return
        if state == "down":
            self.send_response(503)
            self.send_header("Content-Length", "0")
            self.cors()
            self.end_headers()
            return
        cursor = parse_qs(url.query).get("after", [""])[0]
        all_rows = json.loads((FIXTURE / "catalog.json").read_text())
        rows = [row for row in all_rows if row["id"] > cursor]
        # Uma entrada por página para forçar a travessia do cursor em uma coleção pequena.
        data = dict(items=rows[:1], next_after=rows[0]["id"] if len(rows) > 1 else None)
        raw = json.dumps(data).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.cors()
        self.end_headers()
        self.wfile.write(raw)

    def cors(self):
        if self.headers.get("Origin") == PORTAL:
            self.send_header("Access-Control-Allow-Origin", PORTAL)
        self.send_header("Vary", "Origin")
        self.send_header("Cache-Control", "no-store")


if sys.argv[1] == "generate":
    generate()
else:
    HTTPServer(("0.0.0.0", 8000), Catalog).serve_forever()
