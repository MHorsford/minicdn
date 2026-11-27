"""Compara a mídia publicada em dois projetos Compose com portas separadas."""

import hashlib
import json
import os
import sys
from urllib.parse import urlsplit

import smoke


def load(env_file, project):
    prior = os.environ.copy()
    os.environ.update(COMPOSE_ENV_FILES=env_file, COMPOSE_PROJECT_NAME=project)
    try:
        smoke.MANAGER = smoke.config("MANAGER_URL")
        smoke.ORIGIN = smoke.config("ORIGIN_URL")
        smoke.AUTHORIZATION = "Basic " + smoke.base64.b64encode(
            f"{smoke.config('ADMIN_USER')}:{smoke.config('ADMIN_PASSWORD')}".encode()
        ).decode()
        assert all(urlsplit(url).hostname == "127.0.0.1"
                   for url in (smoke.MANAGER, smoke.ORIGIN))
        for service, internal_port, url in (("media-manager", "8000", smoke.MANAGER),
                                            ("origin", "80", smoke.ORIGIN)):
            binding = smoke.run(*smoke.COMPOSE, "port", service, internal_port).decode().strip()
            assert binding == urlsplit(url).netloc, binding
        _, data = smoke.request(smoke.MANAGER + "/api/media", authenticate=True)
        catalog = json.loads(data)
        videos = {}
        for row in catalog:
            if row["status"] != "publicado":
                continue
            url = row["hls_url"]
            assert url.startswith(smoke.ORIGIN + "/videos/")
            headers, manifest = smoke.request(url, headers={"Origin": smoke.MANAGER})
            assert headers["Access-Control-Allow-Origin"] == smoke.MANAGER
            files = [line for line in manifest.decode().splitlines() if line and not line.startswith("#")]
            hashes = {}
            for name in files:
                segment = smoke.request(url.rsplit("/", 1)[0] + "/" + name)[1]
                hashes[name] = hashlib.sha256(segment).hexdigest()
            videos[row["id"]] = (urlsplit(url).path, manifest, hashes)
        assert videos, "Restaure ao menos um vídeo publicado"
        return smoke.MANAGER, smoke.ORIGIN, catalog, videos
    finally:
        os.environ.clear()
        os.environ.update(prior)


if __name__ == "__main__":
    source_project, target_project = sys.argv[1:] or (
        "minicdn-phase01-check", "minicdn-phase01-restore",
    )
    original = load(".env.phase01-test", source_project)
    restored = load(".env.phase01-restore", target_project)
    assert original[0] != restored[0] and original[1] != restored[1]
    # updated_at pode refletir a reconciliação de startup. A URL tem o novo host/porta.
    def metadata(rows):
        return [{k: v for k, v in row.items() if k not in {"hls_url", "updated_at"}}
                for row in rows]

    assert metadata(original[2]) == metadata(restored[2])
    assert original[3] == restored[3]
    for media_id, (_path, _manifest, hashes) in restored[3].items():
        print(f"O11/O12 PASSOU · {media_id} · {len(hashes)} segmentos restaurados com SHA-256 idênticos.")
    print("Catálogo preservado, dois binds loopback, portas distintas, URL reconstruída e CORS atualizado.")
