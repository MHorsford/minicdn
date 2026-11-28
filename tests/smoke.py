"""Validação destrinchada do Origin em um projeto Compose local e exclusivo."""

import base64
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import subprocess
import time
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
COMPOSE = ("docker", "compose")
ACTION = {"X-MiniCDN-Action": "1"}
BOUNDARY = "mini-cdn-test-boundary"


def run(*command, input=None):
    result = subprocess.run(command, cwd=ROOT, input=input, capture_output=True, check=False)
    if result.returncode:
        raise RuntimeError(f"{command[:4]} saiu com código {result.returncode}: "
                           f"{result.stderr.decode(errors='replace')[-1800:]}")
    return result.stdout


def manager(*command, input=None):
    return run(*COMPOSE, "exec", "-T", "media-manager", *command, input=input)


def config(key):
    return manager("printenv", key).decode().strip()


def wait_for_services():
    for _ in range(45):
        try:
            if all(urlopen(config_url + "/healthz", timeout=2).status == 200
                   for config_url in (MANAGER, ORIGIN)):
                return
        except OSError:
            time.sleep(1)
    raise RuntimeError("Serviços não responderam aos health checks pelo host")


def request(url, expected=200, method="GET", data=None, headers=None, authenticate=False):
    headers = dict(headers or {})
    if authenticate:
        headers["Authorization"] = AUTHORIZATION
    try:
        response = urlopen(Request(url, data=data, headers=headers, method=method), timeout=20)
    except HTTPError as error:
        response = error
    with response:
        body = response.read()
        assert response.status == expected, (response.status, expected, urlsplit(url).path,
                                             body[:250])
        return response.headers, body


def submit(title, source, expected=202, profile="720p", segment=2, stream_type=None):
    fields = {"title": title, "profile": profile, "segment_seconds": str(segment)}
    if stream_type is not None:
        fields["stream_type"] = stream_type
    body = bytearray()
    for name, value in fields.items():
        body.extend(f'--{BOUNDARY}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode())
    body.extend(f'--{BOUNDARY}\r\nContent-Disposition: form-data; name="file"; '
                'filename="demo.mp4"\r\nContent-Type: video/mp4\r\n\r\n'.encode())
    body.extend(source)
    body.extend(f"\r\n--{BOUNDARY}--\r\n".encode())
    _, output = request(MANAGER + "/api/media", expected, "POST", bytes(body),
                        {**ACTION, "Content-Type": f"multipart/form-data; boundary={BOUNDARY}"},
                        authenticate=True)
    return json.loads(output)


def status(media_id, expected, retry=True):
    for _ in range(120 if retry else 1):
        _, output = request(MANAGER + "/api/media/" + media_id, authenticate=True)
        row = json.loads(output)
        if row["status"] == expected:
            return row
        if row["status"] in {"falhou", "publicado"}:
            break
        time.sleep(0.5)
    raise AssertionError((expected, row["status"], row["error"]))


def verify_hls(row, has_audio, expected_duration=8):
    url = row["hls_url"]
    assert url.startswith(ORIGIN + "/videos/")
    headers, manifest = request(url, headers={"Origin": MANAGER})
    assert headers.get_content_type() == "application/vnd.apple.mpegurl"
    assert headers["Access-Control-Allow-Origin"] == MANAGER
    assert headers["Vary"] == "Origin"
    other, _ = request(url, headers={"Origin": "https://outro.example"})
    assert other["Access-Control-Allow-Origin"] is None
    assert headers["Cache-Control"].startswith("public, max-age=")
    assert headers["ETag"] and headers["Content-Length"] == str(len(manifest))
    validation, _ = request(url, 304, headers={"If-None-Match": headers["ETag"]})
    assert validation["Cache-Control"].startswith("public")
    head, empty = request(url, method="HEAD")
    assert not empty and head["Content-Length"] == headers["Content-Length"]
    lines = manifest.decode().splitlines()
    assert lines[0] == "#EXTM3U" and lines[-1] == "#EXT-X-ENDLIST"
    assert "#EXT-X-PLAYLIST-TYPE:VOD" in lines
    durations = [float(line[8:].partition(",")[0]) for line in lines if line.startswith("#EXTINF:")]
    names = [line for line in lines if line and not line.startswith("#")]
    assert len(names) == len(durations) == row["segments"] and abs(sum(durations) - expected_duration) <= 0.1
    segment_bytes = 0
    folder = url.rsplit("/", 1)[0]
    first_hash = None
    for name in names:
        assert re.fullmatch(r"segment[0-9]{5}\.ts", name)
        segment_headers, body = request(folder + "/" + name)
        assert body and segment_headers.get_content_type() == "video/mp2t"
        assert segment_headers["Content-Length"] == str(len(body))
        segment_bytes += len(body)
        if first_hash is None:
            first_hash = hashlib.sha256(body).hexdigest()
            relative = urlsplit(folder).path + "/" + name
            stored_hash = manager("sha256sum", "/media/public" + relative).decode().split()[0]
            assert first_hash == stored_hash
            ranged, part = request(folder + "/" + name, 206, headers={"Range": "bytes=0-187"})
            assert part == body[:188] and ranged["Content-Range"] == f"bytes 0-187/{len(body)}"
    assert row["bytes"] == segment_bytes + len(manifest)
    assert row["bitrate"] == round(segment_bytes * 8 / sum(durations))
    missing, _ = request(folder + "/segment99999.ts", 404)
    assert missing["Cache-Control"] == "no-store"
    internal_url = "http://origin" + urlsplit(url).path
    probe = manager("ffprobe", "-v", "error", "-show_entries", "stream=codec_name",
                    "-of", "json", internal_url)
    codecs = {stream["codec_name"] for stream in json.loads(probe)["streams"]}
    assert codecs == ({"h264", "aac"} if has_audio else {"h264"})
    manager("ffmpeg", "-v", "error", "-xerror", "-i", internal_url,
            "-map", "0:v:0", "-map", "0:a:0?", "-f", "null", "-")
    print(f"O02–O05 PASSOU · {row['id']} · codecs={sorted(codecs)} · "
          f"resolução={row['width']}x{row['height']} · EXTINF={durations} · "
          f"{row['bytes']} bytes · {row['bitrate']} bit/s · SHA-256={first_hash}", flush=True)
    print("  GET 200, HEAD 200, ETag/304, Range 206, 404/no-store, MIME, CORS e decodificação HTTP (saída 0).")
    print("  Manifesto " + " | ".join(lines))


def reject_chunked():
    endpoint = urlsplit(MANAGER)
    assert endpoint.scheme == "http"
    conn = http.client.HTTPConnection(endpoint.hostname, endpoint.port, timeout=30)
    limit = int(config("MAX_UPLOAD_MIB")) * 1024 * 1024

    def payload():
        yield (f'--{BOUNDARY}\r\nContent-Disposition: form-data; name="file"; '
               'filename="limite.mp4"\r\n\r\n').encode()
        for _ in range(limit // 65536):
            yield b"m" * 65536
        yield b"m\r\n" + f"--{BOUNDARY}--\r\n".encode()

    try:
        conn.request("POST", "/api/media", body=payload(), headers={
            **ACTION, "Authorization": AUTHORIZATION, "Transfer-Encoding": "chunked",
            "Content-Type": f"multipart/form-data; boundary={BOUNDARY}",
        }, encode_chunked=True)
        response = conn.getresponse()
        error = json.loads(response.read())
        assert response.status == 413 and "limite" in error["detail"]
    finally:
        conn.close()


def corrupt_media(source):
    modified = bytearray(source)
    cursor = 0
    while cursor + 8 <= len(source):
        size = int.from_bytes(source[cursor:cursor+4])
        assert size >= 8
        if source[cursor+4:cursor+8] == b"mdat":
            modified[cursor+8:cursor+size] = bytes(size - 8)
        cursor += size
    assert modified != source
    return modified


def exercise_recovery(published):
    interrupted = uuid4().hex
    version = uuid4().hex
    orphan = uuid4().hex
    published_version = urlsplit(published["hls_url"]).path.split("/")[-2]
    orphan_url = ORIGIN + f"/videos/{orphan}/{version}/segment00000.ts"
    manager("python", "-c", """
from pathlib import Path
import shutil
import sqlite3
import sys

interrupted, version, complete, complete_version, orphan = sys.argv[1:]
with sqlite3.connect('/state/catalog.sqlite3') as db:
    db.execute("UPDATE media SET status='processando' WHERE id=?", (complete,))
    db.execute("INSERT INTO media (id,version,title,status) VALUES (?,?,?,'processando')",
               (interrupted, version, 'Interrupção sintética'))
stage = Path('/media/staging') / interrupted
stage.mkdir()
(stage / 'index.m3u8').write_text('#EXTM3U\\n')
(Path('/state/uploads') / (interrupted + '.mp4')).write_bytes(b'incompleto')
legacy = Path('/media/staging') / ('deleted-' + interrupted)
legacy.mkdir()
(legacy / 'residuo').write_bytes(b'residuo sintetico')
public = Path('/media/public/videos')
current = public / complete / complete_version
shutil.copytree(current, public / orphan / version)
shutil.copyfile(current / 'segment00000.ts', current / 'segment99999.ts')
""", interrupted, version, published["id"], published_version, orphan)
    published_segment = published["hls_url"].replace("index.m3u8", "segment00000.ts")
    extra_url = published_segment.replace("segment00000.ts", "segment99999.ts")
    original_hash = hashlib.sha256(request(orphan_url)[1]).hexdigest()
    assert hashlib.sha256(request(extra_url)[1]).hexdigest() == original_hash
    run(*COMPOSE, "restart", "media-manager")
    wait_for_services()
    assert status(published["id"], "publicado")["hls_url"] == published["hls_url"]
    error = status(interrupted, "falhou")["error"]
    assert "interrompida" in error
    manager("test", "!", "-e", f"/media/staging/{interrupted}")
    manager("test", "!", "-e", f"/state/uploads/{interrupted}.mp4")
    request(ORIGIN + f"/videos/{interrupted}/{version}/index.m3u8", 404)
    request(orphan_url, 404)
    request(extra_url, 404)
    manager("test", "!", "-e", f"/media/staging/deleted-{interrupted}")
    manager("python", "-c", """
from pathlib import Path
import hashlib
import sys

orphan, version, interrupted, expected, complete, complete_version = sys.argv[1:]
private = Path('/media/staging/quarantine')
segment, = private.glob(f'public-{orphan}-*/{version}/segment00000.ts')
residue, = private.glob(f'legacy-{interrupted}-*/residuo')
extra, = private.glob(f'extra-{complete}-{complete_version}-segment99999.ts-*')
assert hashlib.sha256(segment.read_bytes()).hexdigest() == expected
assert hashlib.sha256(extra.read_bytes()).hexdigest() == expected
assert residue.read_bytes() == b'residuo sintetico'
""", orphan, version, interrupted, original_hash, published["id"], published_version)
    assert hashlib.sha256(request(published_segment)[1]).hexdigest() == original_hash
    print("Recuperação PASSOU · pasta órfã e segmento sem referência 200→404, hashes preservados e resíduo legado em quarentena.")
    print("O09 PASSOU · estado interrompido reconciliado após restart real, staging limpo e versão completa preservada.")


def main():
    global MANAGER, ORIGIN, AUTHORIZATION
    if os.getenv("MINICDN_TEST_EXCLUSIVE") != "1":
        raise SystemExit("Use um projeto Compose local exclusivo com MINICDN_TEST_EXCLUSIVE=1.")
    run(*COMPOSE, "config", "--quiet")
    run(*COMPOSE, "exec", "-T", "origin", "nginx", "-t")
    MANAGER, ORIGIN = config("MANAGER_URL"), config("ORIGIN_URL")
    assert all(urlsplit(url).hostname in {"127.0.0.1", "localhost"} for url in (MANAGER, ORIGIN))
    assert int(config("MAX_UPLOAD_MIB")) <= 8, "Configure MAX_UPLOAD_MIB até 8 para este teste"
    AUTHORIZATION = "Basic " + base64.b64encode(
        f"{config('ADMIN_USER')}:{config('ADMIN_PASSWORD')}".encode()).decode()
    wait_for_services()
    assert json.loads(request(MANAGER + "/api/media", authenticate=True)[1]) == [], "Use catálogo vazio"
    ps = run(*COMPOSE, "ps", "--format", "json").strip()
    services = json.loads(ps) if ps.startswith(b"[") else [json.loads(line) for line in ps.splitlines()]
    assert {entry["Service"]: entry["Health"] for entry in services} == {
        "media-manager": "healthy", "origin": "healthy",
    }
    print("O01 PASSOU · Compose config, nginx -t e os dois health checks.", flush=True)

    request(MANAGER + "/api/media", 401, "POST", b"")
    request(MANAGER + "/api/media", 403, "POST", b"", authenticate=True)
    request(MANAGER + "/api/media", 403, "POST", b"",
            {**ACTION, "Origin": "https://outro.example"}, authenticate=True)
    request(MANAGER + "/api/media/identificador-invalido", 422, authenticate=True)
    request(ORIGIN + "/staging/index.m3u8", 404)
    request(ORIGIN + "/state/catalog.sqlite3", 404)
    submit("Vazio", b"", 400)
    reject_chunked()
    invalid = status(submit("Inválido", b"arquivo sintetico")["id"], "falhou")
    assert invalid["error"] and invalid["hls_url"] is None
    print("O08 PASSOU · autenticação e proteção de escrita, caminho, staging, SQLite, vazio, inválido e 413 sem Content-Length.",
          flush=True)

    audio = run("bash", "scripts/generate-demo.sh", "audio")
    silent = run("bash", "scripts/generate-demo.sh", "silent")
    first = status(submit("Sintético com áudio", audio)["id"], "publicado")
    second = status(submit("Sintético sem áudio", silent, profile="480p", segment=4)["id"], "publicado")
    verify_hls(first, True)
    verify_hls(second, False)
    failure = status(submit("MP4 com dados corrompidos", corrupt_media(silent))["id"], "falhou")
    assert failure["hls_url"] is None and failure["error"] and "FFmpeg" in failure["error"]
    manager("test", "!", "-e", f"/media/public/videos/{failure['id']}")
    print(f"O09 · falha após ffprobe: {failure['error']} Nenhuma publicação parcial.")
    exercise_recovery(first)
    run(*COMPOSE, "up", "-d", "--force-recreate", "--wait")
    wait_for_services()
    for row in (first, second):
        assert status(row["id"], "publicado")["hls_url"] == row["hls_url"]
        request(row["hls_url"])
    print("O07 PASSOU · recriação dos dois contêineres manteve IDs, catálogo, URLs e manifesto HTTP.")

    request(MANAGER + "/api/media/" + second["id"], 204, "DELETE",
            headers=ACTION, authenticate=True)
    request(MANAGER + "/api/media/" + second["id"], 404, authenticate=True)
    request(second["hls_url"], 404)
    print("O11 · DELETE confirmado pela API, catálogo ausente e URL retirada do Origin.")

    request(first["hls_url"], method="HEAD")
    segment_url = first["hls_url"].replace("index.m3u8", "segment00000.ts")
    request(segment_url, 206, headers={"Range": "bytes=0-187"})
    logs = run(*COMPOSE, "logs", "--no-color", "--no-log-prefix", "origin").decode().splitlines()
    entries = [json.loads(line) for line in logs if line.startswith('{"timestamp_utc"')]
    assert any(row["method"] == "HEAD" and row["body_bytes_sent"] == 0 for row in entries)
    data = next(row for row in entries if row["status"] == 206 and row["body_bytes_sent"] == 188)
    assert data["request_time"] >= 0 and data["request_id"] and data["uri"].endswith(".ts")
    data["remote_addr"] = "[redigido]"
    print("O10 PASSOU · " + json.dumps(data, ensure_ascii=False))


if __name__ == "__main__":
    main()
