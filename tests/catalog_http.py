"""P01–P03 e regressões HTTP/HLS com mídias sintéticas no projeto isolado."""
import base64
from concurrent.futures import ThreadPoolExecutor
from collections import Counter
import hashlib
import json
import os
import selectors
import subprocess
from threading import Barrier
import time

import smoke

PROXY = "http://127.0.0.1:47089"
ORIGIN = "http://127.0.0.1:47080"
ADMIN = "http://127.0.0.1:47083"
PORTAL = "http://127.0.0.1:8090"
CATALOG = "/api/v1/catalog"
MISSING = "f" * 32
PUBLIC = {"id", "title", "stream_type", "duration_seconds", "segment_seconds", "manifest_path", "qualities"}
QUALITY = {"profile", "width", "height", "target_bitrate_kbps", "average_bandwidth_bps",
           "bandwidth_bps", "segment_count"}


def request(path, code=200, *, method="GET", headers=None, base=PROXY):
    return smoke.request(base + path, code, method, headers=headers)


def catalog(path="", code=200, headers=None):
    time.sleep(0.21)
    h, body = request(CATALOG + path, code, headers=headers)
    assert h.get_all("Cache-Control") == ["no-store"]
    assert h.get_all("Vary") == ["Origin"]
    assert "Access-Control-Allow-Credentials" not in h
    return h, json.loads(body)


def media_source():
    return smoke.manager(
        "ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=30",
        "-t", "8", "-an", "-c:v", "libx264", "-threads:v", "1", "-filter_threads", "1",
        "-pix_fmt", "yuv420p", "-preset", "ultrafast", "-movflags", "+frag_keyframe+empty_moov",
        "-f", "mp4", "pipe:1",
    )


def seeds():
    # A consulta SQL é exercitada com todos os estados numa base em memória
    # separada antes de injetar somente falha e uma linha legada na fixture real.
    smoke.manager("python", "-", input=b"""
import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory
from app.catalog import Catalog
with TemporaryDirectory() as root:
    db = Catalog(Path(root)/'unit.db')
    with db.connect() as sql:
        statuses = ('recebido','aguardando','processando','publicando','falhou','removendo')
        sql.executemany('INSERT INTO media(id,version,status) VALUES(?,?,?)',
                        [(f'{i:032x}', 'a'*32, status) for i,status in enumerate(statuses)])
        sql.executemany('INSERT INTO media(id,version,status) VALUES(?,?,?)',
                        [(f'{i:032x}', 'a'*32, 'publicado') for i in range(10,115)])
        sql.execute("INSERT INTO media(id,version,status) VALUES(?,?,?)", ('z'*32, '../secreto', 'publicado'))
    for i in range(len(statuses)):
        assert db.public_item(f'{i:032x}') is None
    rows = db.public_page('',100)
    assert len(rows) == 101 and rows[0]['id'] == f'{10:032x}'
    assert len(db.public_page(rows[99]['id'],100)) == 5
    assert db.public_item('z'*32) is None
with sqlite3.connect('/state/catalog.sqlite3', timeout=5) as sql:
    sql.execute("INSERT INTO media(id,version,status,error) VALUES(?,?,?,?)",
                ('f'*32, 'b'*32, 'falhou', 'diagnostico-privado-sintetico'))
    sql.execute("INSERT INTO media(id,version,status,title) VALUES(?,?,?,?)",
                ('e'*32, 'b'*32, 'publicado', 'Registro legado de teste'))
""")


def validate_catalog(publication):
    media_id = publication["id"]
    h, page = catalog("?limit=1", headers={"Origin": PORTAL})
    assert h.get_all("Access-Control-Allow-Origin") == [PORTAL]
    assert set(page) == {"items", "next_after"} and len(page["items"]) == 1
    assert page["next_after"] == page["items"][0]["id"]
    _, rest = catalog("?limit=1&after=" + page["next_after"])
    items = [*page["items"], *rest["items"]]
    assert rest["next_after"] is None and [entry["id"] for entry in items] == sorted((media_id, "e"*32))
    for entry in items:
        assert set(entry) == PUBLIC and entry["stream_type"] == "fixed"
        assert len(entry["qualities"]) == 1 and set(entry["qualities"][0]) == QUALITY
        assert entry["manifest_path"].startswith("/videos/" + entry["id"])
        _, detail = catalog("/" + entry["id"])
        assert entry == detail
    legacy = next(entry for entry in items if entry["id"] == "e"*32)
    assert legacy["duration_seconds"] is None and all(x is None for x in legacy["qualities"][0].values())
    actual = next(entry for entry in items if entry["id"] == media_id)
    assert PROXY + actual["manifest_path"] == publication["hls_url"]
    assert actual["qualities"][0]["average_bandwidth_bps"] == publication["bitrate"]
    assert actual["qualities"][0]["bandwidth_bps"] is None
    assert catalog("/" + MISSING, 404)[1] == {"detail": "Vídeo publicado não encontrado."}
    assert "diagnostico-privado-sintetico" not in json.dumps(items)
    for query in ("?limit=101", "?limit=0", "?after=invalid"):
        catalog(query, 422)
    h, _ = catalog(headers={"Origin": "https://outro.example.invalid"})
    assert "Access-Control-Allow-Origin" not in h
    print("P01 PASSOU · paginação, 404, esquema explícito, estados privados e nulabilidade do legado.")


def validate_frontier(media_id):
    for path in ("/", "/api/media", "/api/media/" + media_id, "/static/panel.js",
                 CATALOG + "/", CATALOG + "/malformado"):
        request(path, 404)
    for method in ("POST", "DELETE", "OPTIONS", "HEAD"):
        for path in (CATALOG, CATALOG + "/" + media_id):
            h, _ = request(path, 405, method=method)
            assert h["Allow"] == "GET"
    request("/api/media/" + media_id, 401, base=ADMIN)
    request("/api/media/" + media_id, 401, method="DELETE", base=ADMIN)
    smoke.request(ADMIN + "/api/media/" + media_id, 403, "DELETE",
                  headers={"X-MiniCDN-Action": "1", "Origin": PORTAL}, authenticate=True)
    h, _ = request(CATALOG, headers={"Authorization": "Basic synthetic-ignore", "Cookie": "x=synthetic"})
    assert "Set-Cookie" not in h
    print("P02 · proxy restrito a GET, admin 401/403 e API administrativa fora do host de mídia.")


def response_status():
    try:
        with smoke.urlopen(PROXY + CATALOG, timeout=8) as response:
            return response.getcode()
    except smoke.HTTPError as error:
        with error:
            return error.code


def validate_limits():
    time.sleep(2.4)
    with subprocess.Popen(
        [*smoke.COMPOSE, "exec", "-T", "media-manager", "python", "-u", "-c",
         "import select, sqlite3, sys;"
         "db=sqlite3.connect('/state/catalog.sqlite3',timeout=5);"
         "db.execute('BEGIN EXCLUSIVE');print('locked',flush=True);"
         "select.select([sys.stdin],[],[],10);db.rollback()"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE,
    ) as lock:
        try:
            with selectors.DefaultSelector() as selector:
                selector.register(lock.stdout, selectors.EVENT_READ)
                assert selector.select(12) and lock.stdout.readline().strip() == b"locked"
            barrier = Barrier(5, timeout=3)
            def concurrent(_):
                barrier.wait()
                return response_status()
            with ThreadPoolExecutor(max_workers=5) as pool:
                connections = Counter(pool.map(concurrent, range(5)))
            assert connections[429] == 1 and connections[504] == 4, connections
        finally:
            lock.stdin.close()
            try:
                lock.wait(timeout=13)
            except subprocess.TimeoutExpired:
                lock.kill()
                lock.wait(timeout=3)
    time.sleep(2.4)
    rate = Counter(response_status() for _ in range(18))
    assert set(rate) == {200, 429}, rate
    print(f"P02 PASSOU · conexões {dict(sorted(connections.items()))}; taxa {dict(sorted(rate.items()))}.")


def main():
    assert os.environ["COMPOSE_PROJECT_NAME"].startswith("minicdn-phase04-1-")
    smoke.COMPOSE = ("timeout", "-k", "3s", "25s", "docker", "compose")
    smoke.ORIGIN, smoke.MANAGER = PROXY, ADMIN
    smoke.AUTHORIZATION = "Basic " + base64.b64encode(("admin:" + os.environ["CATALOG_TEST_PASSWORD"]).encode()).decode()
    assert catalog()[1] == {"items": [], "next_after": None}
    request("/", 401, base=ADMIN)
    source = media_source()
    media_id = smoke.submit("Catálogo 04.1 sintético", source, profile="360p")["id"]
    published = smoke.status(media_id, "publicado")
    smoke.verify_hls(published, has_audio=False)
    seeds()
    validate_catalog(published)
    validate_frontier(media_id)
    manifest_url = published["hls_url"]
    manifest_path = manifest_url.removeprefix(PROXY)
    headers, manifest = request(manifest_path, headers={"Origin": PORTAL})
    assert headers["Access-Control-Allow-Origin"] == PORTAL and headers["Timing-Allow-Origin"] == PORTAL
    assert "ETag" in headers["Access-Control-Expose-Headers"]
    no_cors, _ = request(manifest_path, headers={"Origin": "https://outro.example.invalid"})
    assert "Access-Control-Allow-Origin" not in no_cors and "Timing-Allow-Origin" not in no_cors
    assert request(manifest_path, headers={"Origin": ADMIN})[0]["Access-Control-Allow-Origin"] == ADMIN

    removed = smoke.submit("Excluir do catálogo", source, profile="360p")["id"]
    removed_row = smoke.status(removed, "publicado")
    catalog("/" + removed)
    smoke.request(ADMIN + "/api/media/" + removed, 204, "DELETE", headers=smoke.ACTION, authenticate=True)
    catalog("/" + removed, 404)
    request(removed_row["hls_url"].removeprefix(PROXY), 404)
    validate_limits()

    paths = [manifest_path, *(manifest_path.rsplit("/", 1)[0] + "/" + name
                              for name in manifest.decode().splitlines() if name and not name.startswith("#"))]
    hashes = {p: hashlib.sha256(request(p)[1]).hexdigest() for p in paths}
    subprocess.run([*smoke.COMPOSE, "stop", "-t", "5", "media-manager"], check=True, timeout=28)
    try:
        with smoke.urlopen(smoke.Request(PROXY + CATALOG, headers={"Origin": PORTAL}), timeout=8) as response:
            raise AssertionError(f"O catálogo ainda respondeu {response.status} após parar o Manager")
    except smoke.HTTPError as error:
        with error:
            failure_status = error.code
            assert failure_status in (502, 504), failure_status
            assert error.headers["Cache-Control"] == "no-store"
            assert error.headers["Access-Control-Allow-Origin"] == PORTAL
    request("/healthz", base=ORIGIN)
    for p, expected in hashes.items():
        for endpoint in (ORIGIN, PROXY):
            assert hashlib.sha256(request(p, base=endpoint)[1]).hexdigest() == expected
    print(f"P03 PASSOU · catálogo {failure_status} com Manager parado; {len(paths)} hashes HLS mantidos direto e pelo proxy.")


if __name__ == "__main__":
    main()
