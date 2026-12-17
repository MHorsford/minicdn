
"""Smoke GET/HEAD autorizado do catálogo público e uma publicação existente."""
import json
import re
import sys
from urllib.request import HTTPRedirectHandler, Request, build_opener

ORIGIN = sys.argv[1]
assert re.fullmatch(r"https://[a-z0-9.-]+(?::[0-9]{1,5})?", ORIGIN)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


opener = build_opener(NoRedirect())
CORS = "http://127.0.0.1:8090"


def get(path, method="GET", limit=65536):
    req = Request(ORIGIN + path, headers={"Origin": CORS}, method=method)
    with opener.open(req, timeout=10) as response:
        assert response.url == ORIGIN + path and response.status == 200
        assert response.headers.get("Access-Control-Allow-Origin") == CORS
        data = response.read(limit + 1)
        assert len(data) <= limit
        return data, response.headers.get_content_type()


catalog = json.loads(get("/api/v1/catalog?limit=20")[0])
items = catalog["items"]
assert items
mode = sys.argv[2] if len(sys.argv) > 2 else "fixed"
row = next((item for item in items if item["stream_type"] == mode), None)
if row is None:
    print("Modalidade não encontrada na primeira página.", mode)
    raise SystemExit(0)
path = row["manifest_path"]
assert re.fullmatch(r"/videos/[a-f0-9]{32}/[a-f0-9]{32}/(?:index|master)\.m3u8", path)
body, mime = get(path)
assert mime == "application/vnd.apple.mpegurl" and body.startswith(b"#EXTM3U")
reference, = [line for line in body.decode().splitlines() if line and not line.startswith("#")][:1]
if path.endswith("/index.m3u8"):
    assert re.fullmatch(r"segment[0-9]{5}\.ts", reference)
    body, mime = get(path.rsplit("/", 1)[0] + "/" + reference, "HEAD", 0)
    assert mime == "video/mp2t"
    print("HTTPS GET catálogo/manifesto fixo + HEAD segmento 200, CORS 8090. Sem corpo de segmento.")
else:
    assert re.fullmatch(r"(360p|480p|720p)/index\.m3u8",reference)
    _, mime = get(path.rsplit("/", 1)[0] + "/" + reference, "HEAD", 0)
    assert mime == "application/vnd.apple.mpegurl"
    print("HTTPS GET catálogo/master + HEAD playlist de variante 200, CORS 8090.")
print("Modalidades observadas na primeira página:", sorted({item["stream_type"] for item in items}),
      "página final:", catalog["next_after"] is None)
