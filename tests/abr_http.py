"""Validação HTTP em projetos locais exclusivos criados por run_phase04_2.sh."""
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import time
from urllib.error import HTTPError
from urllib.request import urlopen
from urllib.parse import urlsplit

import robustness
import smoke

smoke.MANAGER = "http://127.0.0.1:47083"
smoke.ORIGIN = "http://127.0.0.1:47089"
DIRECT = "http://127.0.0.1:47080"
EDGES = ["http://127.0.0.1:47181", "http://127.0.0.1:47182"]
smoke.AUTHORIZATION = "Basic " + base64.b64encode(
    ("admin:" + os.environ["CATALOG_TEST_PASSWORD"]).encode()).decode()
smoke.COMPOSE = ("timeout", "-k", "3s", "30s", "docker", "compose")
request = smoke.request
work = Path(os.environ["ABR_WORK"])
evidence = Path(os.environ["ABR_EVIDENCE"])


def sha(body):
    return hashlib.sha256(body).hexdigest()


def record(path, create=False):
    if create:
        (work / "legacy.json").write_text(json.dumps(path))
    else:
        assert path == json.loads((work / "legacy.json").read_text()), "Regressão do vídeo legado"


def publish(file, mode=None, seconds=2, profile="720p"):
    posted = smoke.submit(file, (work / (file + ".mp4")).read_bytes(), profile=profile,
                          segment=seconds, stream_type=mode)
    assert "hls_url" not in posted
    seen = {}
    checked_states = set()
    for _ in range(300):
        row = json.loads(
            request(smoke.MANAGER + posted["status_url"], authenticate=True)[1])
        reported = row.get("active_profile")
        if reported:
            samples = seen.setdefault(reported, [])
            sample = (row["variant_number"], row["variant_total"],
                      row["variant_seconds"], row["progress_seconds"])
            if not samples or sample != samples[-1]:
                samples.append(sample)
        if row["status"] != "publicado":
            assert row["hls_url"] is None
            if row["status"] not in checked_states:
                try:
                    with urlopen(smoke.ORIGIN + "/api/v1/catalog/" + row["id"], timeout=10) as response:
                        assert response.status == 200
                        # O commit pode ocorrer entre as duas leituras HTTP.
                        smoke.status(row["id"], "publicado", retry=False)
                except HTTPError as error:
                    with error:
                        assert error.code == 404
                checked_states.add(row["status"])
        if row["status"] in {"publicado", "falhou"}:
            break
        time.sleep(0.10)
    assert row["status"] == "publicado", row["error"]
    if seen:
        order = [entries[0][0] for entries in seen.values()]
        assert sorted(set(order)) == order
        progress = [value for entries in seen.values() for _, _, _, value in entries]
        assert sorted(progress) == progress
        assert all(0 <= value <= row["duration"] + 1/30 for value in progress)
    print("Publicação", mode or "fixa", seconds, row["width"], row["height"], "progresso observado:",
          json.dumps(seen, ensure_ascii=False), flush=True)
    return row


def walk(base, manifest):
    _, body = request(base + manifest)
    files = {manifest: body}
    for line in body.decode().splitlines():
        if line and not line.startswith("#"):
            path = manifest.rsplit("/", 1)[0] + "/" + line
            files.update(walk(base, path) if path.endswith(".m3u8") else {path: request(base + path)[1]})
    return files


def saved(fixed, create=False):
    path = urlsplit(fixed["hls_url"]).path
    objects = walk(DIRECT, path)
    record({key: sha(body) for key, body in objects.items()}, create)
    return objects


def legacy():
    row = publish("low", seconds=4)
    saved(row, create=True)
    (work / "legacy_id").write_text(row["id"])
    smoke.verify_hls(row, True, expected_duration=3.2)
    print("B01 baseline 04.1 · schema", smoke.manager("python", "-c",
          "import sqlite3; print(sqlite3.connect('/state/catalog.sqlite3').execute('PRAGMA user_version').fetchone()[0])")
          .decode().strip())


def legacy_comparison():
    media_id = (work / "legacy_id").read_text()
    row = smoke.status(media_id, "publicado")
    files = saved(row)
    public = json.loads(request(smoke.ORIGIN + "/api/v1/catalog/" + media_id)[1])
    assert public["manifest_path"].endswith("/index.m3u8") and public["stream_type"] == "fixed"
    assert len(public["qualities"]) == 1 and public["qualities"][0]["bandwidth_bps"] is None
    print("B01 prévia fixa · catálogo, URL e hashes preservados:", len(files), "objetos")


def check_adaptive(row, expected, seconds, test_cache=False):
    path = urlsplit(row["hls_url"]).path
    public = json.loads(request(smoke.ORIGIN + "/api/v1/catalog/" + row["id"])[1])
    assert set(public) == {"id", "title", "stream_type", "duration_seconds", "segment_seconds",
                           "manifest_path", "qualities"}
    assert public["manifest_path"] == path and path.endswith("/master.m3u8")
    assert public["stream_type"] == "adaptive" and public["segment_seconds"] == seconds
    objects = walk(DIRECT, path)
    assert objects[path].decode().count("#EXT-X-STREAM-INF:") == len(expected)
    assert [q["profile"] for q in public["qualities"]] == expected
    assert [q["profile"] for q in row["qualities"]] == expected
    assert sum(map(len, objects.values())) == row["bytes"]
    info = {}
    first_pts = None
    first_audio_pts = None
    for quality in row["qualities"]:
        profile = quality["profile"]
        child = path.replace("master.m3u8", profile + "/index.m3u8")
        lines = objects[child].decode().splitlines()
        assert lines[-1] == "#EXT-X-ENDLIST"
        assert "#EXT-X-INDEPENDENT-SEGMENTS" in lines and "#EXT-X-PLAYLIST-TYPE:VOD" in lines
        segments = [line for line in lines if re.fullmatch(r"segment\d{5}\.ts", line)]
        durations = [float(line[8:-1]) for line in lines if line.startswith("#EXTINF:")]
        assert quality["segment_count"] == len(segments) == len(durations)
        assert all(abs(value - seconds) <= 1/30 for value in durations[:-1])
        assert f'RESOLUTION={quality["width"]}x{quality["height"]},CODECS="{quality["codecs"]}"' \
            in objects[path].decode()
        smoke.manager("ffmpeg", "-nostdin", "-v", "error", "-xerror", "-threads", "1",
                      "-i", "http://origin" + child, "-map", "0:v:0", "-map", "0:a:0?", "-f", "null", "-")
        out = smoke.manager("python", "-c", """
from pathlib import Path
from threading import Event
from types import SimpleNamespace
import sys, time
import json
from app.adaptive import media_probe, packet_boundaries
path, count, has_audio = sys.argv[1:]
folder = Path('/media/public' + path).parent
cfg, deadline, stop = SimpleNamespace(threads=1), time.monotonic()+20, Event()
video = packet_boundaries(folder, int(count), cfg, deadline, stop)
audio = []
if has_audio == "1":
    for sequence in range(int(count)):
        packets = media_probe(folder / f"segment{sequence:05d}.ts",
                              ["-select_streams", "a:0", "-show_packets", "-show_entries",
                               "packet=pts_time,duration_time"], cfg, deadline, stop)["packets"]
        audio.append(float(packets[0]["pts_time"]))
    audio.append(float(packets[-1]["pts_time"]) + float(packets[-1]["duration_time"]))
print(json.dumps({"video": video, "audio": audio}))
""", child, str(len(segments)), str(int("," in quality["codecs"])))
        pts = json.loads(out)
        if first_pts is None:
            first_pts, first_audio_pts = pts["video"], pts["audio"]
        assert len(first_pts) == len(pts["video"])
        assert all(abs(a - b) <= 1/30 + .002 for a, b in zip(first_pts, pts["video"]))
        assert len(first_audio_pts) == len(pts["audio"])
        assert all(abs(a - b) <= 1024/44100 + .002 for a, b in zip(first_audio_pts, pts["audio"]))
        info[profile] = {"metadados": quality, "extinf": durations, "pts": pts,
                         "decodificação_http": True}
        if not test_cache:
            continue
        for obj in [child, *[child.replace("index.m3u8", name) for name in segments]]:
            mime = "application/vnd.apple.mpegurl" if obj.endswith(".m3u8") else "video/mp2t"
            docker_sha = smoke.manager("sha256sum", "/media/public" + obj).decode().split()[0]
            assert docker_sha == sha(objects[obj])
            for edge in EDGES:
                for cache_state in ("MISS", "HIT"):
                    headers, body = request(edge + obj, headers={"Origin": smoke.MANAGER})
                    assert headers.get_content_type() == mime
                    assert headers["X-Cache-Status"] == cache_state, (obj, edge, headers["X-Cache-Status"])
                    assert headers["Access-Control-Allow-Origin"] == smoke.MANAGER
                    assert sha(body) == docker_sha
    if test_cache:
        for edge in EDGES:
            for cache_state in ("MISS", "HIT"):
                headers, body = request(edge + path, headers={"Origin": smoke.MANAGER})
                assert headers["X-Cache-Status"] == cache_state
                assert body == objects[path]
        network_checks(path, objects, expected)
        print("B06 HTTP · dois Edges, objetos distintos por variante, MISS/HIT, MIME, SHA-256, Range, 304 e CORS.")
    print("B02 VOD/PTS/decoder:", json.dumps(info, ensure_ascii=False), flush=True)
    return {key: sha(body) for key, body in objects.items()}


def network_checks(path, objects, expected):
    bad_root = path.rsplit("/", 1)[0]
    selected = f"{bad_root}/{expected[0]}/segment00000.ts"
    assert len(objects[selected]) > 188
    for host in [DIRECT, *EDGES]:
        h, _ = request(host + path, method="HEAD")
        assert h.get_content_type() == "application/vnd.apple.mpegurl"
        ranged, data = request(host + selected, 206, headers={"Range": "bytes=0-187"})
        assert data == objects[selected][:188] and ranged["Content-Range"] == f"bytes 0-187/{len(objects[selected])}"
        segment, _ = request(host + selected)
        request(host + selected, 304, headers={"If-None-Match": segment["ETag"]})
        other, _ = request(host + path, headers={"Origin": "https://outro.example"})
        assert "Access-Control-Allow-Origin" not in other
        request(host + path + "?invalid=1", 400)
        request(host + selected.replace("/segment", "%2fsegment"), 400)
        request(host + path, 403 if host == DIRECT else 405, method="POST")
        request(host + bad_root + "/staging/segment00000.ts", 404)
        request(host + bad_root + "/1080p/index.m3u8", 404)
        error, _ = request(host + bad_root + "/360p/segment99999.ts", 404)
        assert error["Cache-Control"] == "no-store"
    link = "/media/public" + bad_root + "/360p/segment99998.ts"
    smoke.manager("ln", "-s", "segment00000.ts", link)
    try:
        for host in [DIRECT, *EDGES]:
            request(host + link.removeprefix("/media/public"), 404)
    finally:
        smoke.manager("unlink", link)
    id = path.split("/")[2]
    request(smoke.ORIGIN + "/api/v1/catalog/" + id)
    request(smoke.ORIGIN + "/api/v1/catalog/" + id, 405, method="DELETE")
    request(smoke.MANAGER + "/api/media", 401)
    request(smoke.MANAGER + "/api/media/" + id, 403, method="DELETE", authenticate=True)


def check_queue():
    limit = int(smoke.config("MAX_PENDING_JOBS"))
    clients = []
    try:
        for _ in range(limit):
            clients.append(robustness.slow_upload())
        rows = robustness.wait_count(limit)
        smoke.submit("Vaga adicional", b"fixture", expected=429, stream_type="adaptive")
        request(smoke.MANAGER + "/api/media/" + rows[0]["id"], 409, method="DELETE",
                headers=smoke.ACTION, authenticate=True)
    finally:
        for client in clients:
            client.close()
    robustness.wait_count(0)
    print(f"B03/R07.1 fila {limit}, HTTP 429 acima do limite, DELETE 409 durante upload e vagas liberadas.")


def mixed():
    legacy_comparison()
    check_queue()
    fixed = publish("low", "fixed", seconds=10)
    smoke.verify_hls(fixed, True, expected_duration=3.2)
    reject = smoke.submit("refusa perfil único", (work / "low.mp4").read_bytes(),
                          profile="360p", stream_type="adaptive")
    assert "duas resoluções" in smoke.status(reject["id"], "falhou")["error"]
    request(smoke.ORIGIN + "/api/v1/catalog/" + reject["id"], 404)
    smoke.submit("modo desconhecido", (work / "low.mp4").read_bytes(), expected=422, stream_type="errado")
    before = time.monotonic()
    primary = publish("full", "adaptive")
    seconds = round(time.monotonic() - before, 2)
    print(f"B03 job sintético de {primary['duration']} s, 3 variantes em {seconds} s do POST até o polling.")
    first = check_adaptive(primary, ["360p", "480p", "720p"], 2, test_cache=True)
    rows = {primary["id"]: first}
    for length in (4, 6, 10):
        row = publish("small" if length == 4 else "low", "adaptive", length)
        rows[row["id"]] = check_adaptive(row, ["360p", "480p"], length)
        assert row["width"] <= 800 and row["height"] <= 450
        if length == 4:
            assert all("," not in q["codecs"] for q in row["qualities"]), "Fixture sem áudio"
    (work / "object_hashes.json").write_text(json.dumps(rows, indent=2))
    (work / "primary_path").write_text(urlsplit(primary["hls_url"]).path)
    (evidence / "objects.json").write_text(json.dumps(rows, indent=2) + "\n")


def restored():
    legacy_comparison()
    rows = json.loads((work / "object_hashes.json").read_text())
    for media_id, hashes in rows.items():
        row = smoke.status(media_id, "publicado")
        path = urlsplit(row["hls_url"]).path
        assert {p: sha(body) for p, body in walk(DIRECT, path).items()} == hashes
        request(smoke.ORIGIN + "/api/v1/catalog/" + media_id)
    first_id, paths = next(iter(rows.items()))
    request(smoke.MANAGER + "/api/media/" + first_id, 204, method="DELETE",
            headers=smoke.ACTION, authenticate=True)
    request(smoke.ORIGIN + "/api/v1/catalog/" + first_id, 404)
    for path in paths:
        request(DIRECT + path, 404)
    print("B05 restore misto · hashes íntegros de todas as publicações ABR e do legado; exclusão validada.")


def offline():
    path = (work / "primary_path").read_text()
    try:
        with urlopen(smoke.ORIGIN + "/api/v1/catalog", timeout=10) as response:
            raise AssertionError(f"Catálogo respondeu {response.status} com o Manager parado")
    except HTTPError as error:
        with error:
            assert error.code in (502, 504)
            catalog_error = error.code
    rows = json.loads((work / "object_hashes.json").read_text())
    hashes = rows[path.split("/")[2]]
    assert {p: sha(body) for p, body in walk(DIRECT, path).items()} == hashes
    for edge in EDGES:
        headers, body = request(edge + path)
        assert headers["X-Cache-Status"] == "HIT" and sha(body) == hashes[path]
    print("B06 disponibilidade · Origin 200 e Edges HIT com Manager parado. Catálogo HTTP", catalog_error)


def tls():
    path = (work / "primary_path").read_text()
    rows = json.loads((work / "object_hashes.json").read_text())
    children = next(iter(rows.values()))
    expected = os.environ.get("ABR_TLS_CODE", "200")
    headers, body = request(EDGES[0] + path, int(expected))
    if expected == "200":
        assert headers["X-Cache-Status"] == "MISS" and sha(body) == children[path]
    else:
        assert headers["X-Cache-Status"] == "MISS"
    print("B06 TLS local:", expected, os.environ["EDGE_UPSTREAM"])


if __name__ == "__main__":
    actions = {"legacy": legacy, "migrate": legacy_comparison, "mixed": mixed, "restored": restored,
               "offline": offline, "tls": tls}
    actions[sys.argv[1]]()
