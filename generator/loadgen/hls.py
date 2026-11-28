
"""Leitor estrito do subconjunto VOD publicado pelo Mini-CDN."""
import json
import math
import re

HEX = r"[a-f0-9]{32}"
ROOT = re.compile(rf"/videos/({HEX})/({HEX})/(index|master)\.m3u8")
MEDIA = re.compile(rf"/videos/{HEX}/{HEX}/(?:(?:360p|480p|720p)/)?(?:index\.m3u8|segment[0-9]{{5}}\.ts)|/videos/{HEX}/{HEX}/master\.m3u8")
SEG = re.compile(r"segment[0-9]{5}\.ts")
VARIANT = re.compile(r"(360p|480p|720p)/index\.m3u8")
CURSOR = re.compile(HEX)


def lines(data):
    items = data.decode("utf-8").splitlines()
    if not items or items[0] != "#EXTM3U" or len(items) > 3000:
        raise ValueError("Manifesto HLS inválido.")
    return [item for item in items[1:] if item]


def master(data):
    items = lines(data)
    variants = {}
    i = 0
    while i < len(items):
        tag = items[i]
        if tag == "#EXT-X-INDEPENDENT-SEGMENTS" or re.fullmatch(r"#EXT-X-VERSION:\d+", tag):
            i += 1
            continue
        if not tag.startswith("#EXT-X-STREAM-INF:") or i + 1 == len(items):
            raise ValueError("Tag de master incompatível.")
        match = VARIANT.fullmatch(items[i + 1])
        if not match or match[1] in variants:
            raise ValueError("Caminho de variante incompatível.")
        variants[match[1]] = items[i + 1]
        i += 2
    if len(variants) < 2:
        raise ValueError("Master exige pelo menos duas variantes.")
    return variants


def segments(data):
    items = lines(data)
    if not items or items[-1] != "#EXT-X-ENDLIST" or "#EXT-X-PLAYLIST-TYPE:VOD" not in items:
        raise ValueError("Somente playlists VOD fechadas.")
    segments = []
    elapsed = None
    for tag in items[:-1]:
        if re.fullmatch(r"#EXTINF:[0-9]+(?:\.[0-9]+)?,", tag) and elapsed is None:
            elapsed = float(tag[8:-1])
            if not math.isfinite(elapsed) or not 0 < elapsed <= 60:
                raise ValueError("EXTINF inválido.")
        elif SEG.fullmatch(tag) and elapsed is not None:
            if tag != f"segment{len(segments):05d}.ts":
                raise ValueError("Segmentos duplicados ou fora de ordem.")
            segments.append((tag, elapsed))
            elapsed = None
        elif not (tag in ("#EXT-X-INDEPENDENT-SEGMENTS", "#EXT-X-PLAYLIST-TYPE:VOD") or
                  re.fullmatch(r"#EXT-X-(?:VERSION|TARGETDURATION|MEDIA-SEQUENCE):\d+", tag)):
            raise ValueError("Referência ou tag de mídia incompatível.")
    if elapsed is not None or not segments:
        raise ValueError("Segmentos incompletos.")
    return segments


async def catalogue(read):
    assets = {}
    cursor = ""
    for _ in range(20):
        data = await read("/api/v1/catalog?limit=20" + ("&after=" + cursor if cursor else ""))
        doc = json.loads(data)
        items = doc["items"]
        if not isinstance(items, list) or len(items) > 20:
            raise ValueError("Página de catálogo inválida.")
        last = cursor
        for item in items:
            match = ROOT.fullmatch(item["manifest_path"])
            if not match or item["id"] != match[1] or match[1] <= last:
                raise ValueError("Caminho ou ordem do catálogo inválidos.")
            expected = "adaptive" if match[3] == "master" else "fixed"
            if item["stream_type"] != expected:
                raise ValueError("Modalidade incompatível no catálogo.")
            assets[(match[1], match[2])] = (item["manifest_path"], expected)
            last = match[1]
        next_cursor = doc["next_after"]
        if next_cursor is None:
            return assets
        if not isinstance(next_cursor, str) or not CURSOR.fullmatch(next_cursor) or next_cursor != last or last <= cursor:
            raise ValueError("Cursor inválido.")
        cursor = next_cursor
    raise ValueError("Limite de páginas excedido.")


async def inspect(asset, catalog, read):
    path, kind = catalog[(asset.media_id, asset.version)]
    top = await read(path)
    manifests = [(path, top)]
    if kind == "adaptive":
        if asset.profile == "fixed":
            raise ValueError("Selecione uma representação da mídia adaptativa.")
        path = path.rsplit("/", 1)[0] + "/" + master(top)[asset.profile]
        data = await read(path)
        manifests.append((path, data))
    else:
        if asset.profile != "fixed":
            raise ValueError("Mídia fixa exige profile=fixed.")
        data = top
    prefix = path.rsplit("/", 1)[0]
    return manifests, [(prefix + "/" + name, elapsed) for name, elapsed in segments(data)]
