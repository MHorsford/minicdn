"""Preenche o cache de um Edge local a partir de um manifesto VOD versionado."""
import argparse
import hashlib
import re
import time
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, build_opener


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", help="URL do manifesto no Edge em loopback")
    parser.add_argument("--max-segments", type=int, default=100)
    args = parser.parse_args()
    url = urlsplit(args.manifest)
    if (url.scheme != "http" or url.hostname != "127.0.0.1" or url.username is not None
            or url.query or url.fragment or not 1 <= args.max_segments <= 1000
            or not re.fullmatch(r"/videos/[a-f0-9]{32}/[a-f0-9]{32}/index\.m3u8", url.path)):
        parser.error("use o manifesto versionado de um Edge HTTP em 127.0.0.1")

    opener = build_opener(NoRedirect())
    with opener.open(args.manifest, timeout=20) as response:
        manifest = response.read(262_145)
        if len(manifest) > 262_144:
            parser.error("manifesto acima do limite de 256 KiB")
        print(f"index.m3u8 {response.headers.get('X-Cache-Status', '-')} "
              f"{hashlib.sha256(manifest).hexdigest()}")
    lines = manifest.decode().splitlines()
    segments = [line for line in lines if line and not line.startswith("#")]
    if (not lines or lines[0] != "#EXTM3U" or "#EXT-X-ENDLIST" not in lines
            or not 1 <= len(segments) <= args.max_segments
            or not all(re.fullmatch(r"segment[0-9]{5}\.ts", line) for line in segments)):
        parser.error("o manifesto precisa listar somente segmentos MPEG-TS relativos e estar concluído")

    base = args.manifest.rsplit("/", 1)[0]
    for name in segments:
        time.sleep(0.15)
        with opener.open(f"{base}/{name}", timeout=20) as response:
            digest = hashlib.file_digest(response, "sha256").hexdigest()
            print(f"{name} {response.headers.get('X-Cache-Status', '-')} {digest}")


if __name__ == "__main__":
    main()
