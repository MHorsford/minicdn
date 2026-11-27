"""Ensaios de rede locais para um projeto descartável, após backup da coleção sintética."""

import base64
from concurrent.futures import ThreadPoolExecutor
import hashlib
import http.client
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from urllib.parse import urlsplit

import smoke


def configure():
    if os.environ.get("MINICDN_TEST_EXCLUSIVE") != "1":
        raise SystemExit("Use um projeto local exclusivo com MINICDN_TEST_EXCLUSIVE=1.")
    smoke.MANAGER, smoke.ORIGIN = smoke.config("MANAGER_URL"), smoke.config("ORIGIN_URL")
    assert all(urlsplit(url).hostname == "127.0.0.1" for url in (smoke.MANAGER, smoke.ORIGIN))
    password = smoke.config("ADMIN_PASSWORD")
    user = smoke.config("ADMIN_USER")
    smoke.AUTHORIZATION = "Basic " + base64.b64encode(f"{user}:{password}".encode()).decode()


def catalog():
    _, body = smoke.request(smoke.MANAGER + "/api/media", authenticate=True)
    return json.loads(body)


def fingerprint(origin, paths):
    assert urlsplit(origin).hostname == "127.0.0.1"
    hashes = {}
    for manifest in paths:
        path = urlsplit(manifest).path
        _, body = smoke.request(origin + path)
        hashes[path] = hashlib.sha256(body).hexdigest()
        for segment in body.decode().splitlines():
            if segment and not segment.startswith("#"):
                name = path.rsplit("/", 1)[0] + "/" + segment
                _, data = smoke.request(origin + name)
                hashes[name] = hashlib.sha256(data).hexdigest()
    return hashes


def published_snapshot():
    rows = [row for row in catalog() if row["status"] == "publicado"]
    assert rows
    paths = [urlsplit(row["hls_url"]).path for row in rows]
    stable = {row["id"]: {name: row[name] for name in
                          ("title", "profile", "status", "segments", "bytes", "created_at")}
              for row in rows}
    return {"catalog": stable, "paths": sorted(paths), "hashes": fingerprint(smoke.ORIGIN, paths)}


def seed(path):
    assert not catalog(), "O catálogo de teste precisa começar vazio."
    for sound, profile, duration in (("audio", "720p", 2), ("silent", "480p", 4)):
        start = time.monotonic()
        video = smoke.run("bash", "scripts/generate-demo.sh", sound)
        row = smoke.status(smoke.submit("Corpus sintético " + sound, video, profile=profile,
                                       segment=duration)["id"], "publicado")
        smoke.verify_hls(row, sound == "audio")
        elapsed = time.monotonic() - start
        print(f"Amostra {sound}: {len(video)} bytes enviados, {row['duration']:.3f} s de vídeo, "
              f"observação local (geração, upload e verificação) {elapsed:.2f} s.")
    snapshot = published_snapshot()
    path.write_text(json.dumps(snapshot, indent=2) + "\n")
    print(f"Corpus salvo: {len(snapshot['catalog'])} linhas e {len(snapshot['hashes'])} objetos.")


def security():
    smoke.request(smoke.MANAGER + "/api/media", 401)
    smoke.request(smoke.MANAGER + "/api/media", 401, method="POST", data=b"")
    smoke.request(smoke.MANAGER + "/api/media", 403, method="POST", data=b"", authenticate=True)
    smoke.request(smoke.MANAGER + "/api/media", 403, method="POST", data=b"",
                  headers={**smoke.ACTION, "Origin": "https://outra.example"}, authenticate=True)
    smoke.request(smoke.ORIGIN + "/state/catalog.sqlite3", 404)
    smoke.request(smoke.ORIGIN + "/staging/quarantine/index.m3u8", 404)
    smoke.submit("Vazio", b"", 400)
    smoke.reject_chunked()
    invalid = smoke.submit("Sintético inválido", b"arquivo sem MP4")
    assert smoke.status(invalid["id"], "falhou")["hls_url"] is None
    print("R10.1 PASSOU · 401/403, isolamento dos dados, vazio, inválido e limite chunked.")


def wait_count(expected):
    for _ in range(60):
        active = [row for row in catalog() if row["status"] == "recebido"]
        if len(active) == expected:
            return active
        time.sleep(0.2)
    raise AssertionError("As vagas de upload não convergiram.")


def slow_upload():
    url = urlsplit(smoke.MANAGER)
    conn = http.client.HTTPConnection(url.hostname, url.port, timeout=10)
    conn.putrequest("POST", "/api/media")
    conn.putheader("Authorization", smoke.AUTHORIZATION)
    conn.putheader("X-MiniCDN-Action", "1")
    conn.putheader("Content-Type", f"multipart/form-data; boundary={smoke.BOUNDARY}")
    conn.putheader("Content-Length", "4096")
    conn.endheaders()
    conn.send((f'--{smoke.BOUNDARY}\r\nContent-Disposition: form-data; name="file"; '
               'filename="lento.mp4"\r\n\r\nbloco de teste').encode())
    return conn


def concurrent():
    limit = int(smoke.config("MAX_PENDING_JOBS"))
    clients = []
    try:
        for _ in range(limit):
            clients.append(slow_upload())
        active = wait_count(limit)
        smoke.submit("Vaga adicional", b"fixture", 429)
        smoke.request(smoke.MANAGER + "/api/media/" + active[0]["id"], 409, method="DELETE",
                      headers=smoke.ACTION, authenticate=True)
    finally:
        for client in clients:
            client.close()
    wait_count(0)
    video = smoke.run("bash", "scripts/generate-demo.sh", "silent")
    with ThreadPoolExecutor(max_workers=2) as pool:
        submitted = list(pool.map(lambda i: smoke.submit(f"Concorrente {i}", video), range(2)))
    videos = [smoke.status(row["id"], "publicado") for row in submitted]
    victim, protected = videos

    def remove(_):
        endpoint = urlsplit(smoke.MANAGER)
        conn = http.client.HTTPConnection(endpoint.hostname, endpoint.port, timeout=15)
        try:
            conn.request("DELETE", "/api/media/" + victim["id"],
                         headers={**smoke.ACTION, "Authorization": smoke.AUTHORIZATION})
            response = conn.getresponse()
            response.read()
            return response.status
        finally:
            conn.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = sorted(pool.map(remove, range(2)))
    assert statuses in ([204, 204], [204, 404]), statuses
    smoke.request(victim["hls_url"], 404)
    smoke.request(protected["hls_url"])
    print(f"R07.1 PASSOU · limite {limit}, 429, DELETE ativo 409, vagas liberadas, "
          f"2 uploads publicados e DELETE concorrente {statuses}.")


def interrupt():
    # Gera a entrada antes de armar o observador do FFmpeg de conversão.
    video = smoke.run("bash", "scripts/generate-demo.sh", "audio")
    flag = os.environ["COMPOSE_PROJECT_NAME"]
    assert flag.startswith("minicdn-phase01-1-")
    watcher = """
import os, signal, time
from pathlib import Path
print("ready", flush=True)
deadline = time.monotonic() + 18
while time.monotonic() < deadline:
    for comm in Path("/proc").glob("[0-9]*/comm"):
        try:
            if comm.read_text().strip() == "ffmpeg":
                os.kill(int(comm.parent.name), signal.SIGKILL)
                print("FFmpeg SIGKILL confirmado", flush=True)
                raise SystemExit(0)
        except (FileNotFoundError, ProcessLookupError):
            pass
    time.sleep(0.005)
raise SystemExit("FFmpeg não encontrado")
"""
    command = (*smoke.COMPOSE, "exec", "-T", "media-manager", "python", "-u", "-c", watcher)
    with subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, text=True) as process:
        assert process.stdout.readline().strip() == "ready"
        row = smoke.submit("Interrupção real do FFmpeg", video)
        output, _ = process.communicate(timeout=24)
    assert process.returncode == 0 and "SIGKILL confirmado" in output, output
    failed = smoke.status(row["id"], "falhou")
    assert "FFmpeg interrompido" in failed["error"] and failed["hls_url"] is None
    smoke.manager("test", "!", "-e", f"/media/public/videos/{row['id']}")
    archived = smoke.manager("python", "-c", """
from pathlib import Path
import hashlib
import sys

source, = Path('/state/uploads/quarantine').glob(f'upload-{sys.argv[1]}-*')
print(hashlib.sha256(source.read_bytes()).hexdigest())
""", row["id"]).decode().strip()
    assert archived == hashlib.sha256(video).hexdigest()
    resumed = smoke.submit("Publicação após SIGKILL", video)
    assert smoke.status(resumed["id"], "publicado")["hls_url"]
    print("R06.1 PASSOU · SIGKILL real no FFmpeg, original preservado, sem parcial, fila retomou.")


def main():
    operation = sys.argv[1]
    if operation == "origin":
        path = Path(sys.argv[2])
        known = json.loads(path.read_text())
        assert fingerprint(sys.argv[3], known["paths"]) == known["hashes"]
        print(f"Origin entregou {len(known['hashes'])} objetos com hashes idênticos.")
        return
    configure()
    if operation == "seed":
        seed(Path(sys.argv[2]))
    elif operation == "compare":
        snapshot = json.loads(Path(sys.argv[2]).read_text())
        assert published_snapshot() == snapshot
        print(f"Preservados {len(snapshot['catalog'])} itens e {len(snapshot['hashes'])} hashes.")
    elif operation == "recover":
        row = next(row for row in catalog() if row["status"] == "publicado")
        smoke.exercise_recovery(row)
    else:
        {"security": security, "concurrent": concurrent, "interrupt": interrupt}[operation]()


if __name__ == "__main__":
    main()
