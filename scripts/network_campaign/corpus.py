"""Fixture HLS sintética com a mesma variante 720p nos dois manifestos."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
import subprocess

VERSION = "00000000000000000000000000000053"
RENDITIONS = [("360p", 640, 360, 580), ("480p", 854, 480, 1280), ("720p", 1280, 720, 3200)]
DURATION = 168
SEGMENT = 2
FPS = 12


def execute(*args, timeout=180):
    return subprocess.check_output(args, stdin=subprocess.DEVNULL, text=True, timeout=timeout).strip()


def distribution(folder):
    rows, duration = [], None
    for line in (folder / "index.m3u8").read_text().splitlines():
        if line.startswith("#EXTINF"):
            duration = float(line.split(":")[1].split(",")[0])
        if re.fullmatch(r"segment[0-9]{5}\.ts", line):
            path = folder / line
            rows.append({"name": line, "seconds": duration, "bytes": path.stat().st_size,
                         "sha256": sha256(path.read_bytes()).hexdigest()})
            duration = None
    if len(rows) != DURATION//SEGMENT or any(row["seconds"] != SEGMENT for row in rows):
        raise ValueError("A fixture não preservou o alinhamento temporal.")
    stats = json.loads(execute("ffprobe", "-v", "error", "-show_entries",
                               "stream=codec_name,profile,width,height", "-of", "json", str(folder / rows[0]["name"])))
    video = next(s for s in stats["streams"] if s.get("width"))
    return {"first_stream": video, "segments": rows, "seconds": sum(row["seconds"] for row in rows),
            "bytes": sum(row["bytes"] for row in rows)}


def generate(root):
    root.mkdir(exist_ok=False)
    master_path = f"/videos/{2:032x}/{VERSION}"
    fixed_path = f"/videos/{1:032x}/{VERSION}"
    adaptive = root / "public" / master_path[1:]
    fixed = root / "public" / fixed_path[1:]
    quality, profiles = [], {}
    lines = ["#EXTM3U", "#EXT-X-VERSION:3", "#EXT-X-INDEPENDENT-SEGMENTS"]
    for title, width, height, rate in RENDITIONS:
        dest = adaptive / title
        dest.mkdir(parents=True)
        execute("ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-filter_threads", "1",
                "-f", "lavfi", "-i", f"testsrc2=size=1280x720:rate={FPS}:duration={DURATION}",
                "-vf", f"scale={width}:{height}:flags=fast_bilinear", "-c:v", "libx264", "-threads", "1",
                "-pix_fmt", "yuv420p", "-preset", "ultrafast",
                "-b:v", f"{rate}k", "-maxrate", f"{rate}k", "-bufsize", f"{rate}k",
                "-g", str(SEGMENT*FPS), "-keyint_min", str(SEGMENT*FPS), "-sc_threshold", "0",
                "-hls_time", str(SEGMENT), "-hls_playlist_type", "vod", "-hls_flags", "independent_segments",
                "-hls_segment_filename", str(dest/"segment%05d.ts"), str(dest/"index.m3u8"))
        stats = distribution(dest)
        if stats["first_stream"].get("codec_name") != "h264" or (
                stats["first_stream"]["width"], stats["first_stream"]["height"]) != (width, height):
            raise ValueError("Raster ou codec divergente.")
        avg = round(stats["bytes"]*8/stats["seconds"])
        peak = max(round(r["bytes"]*8/r["seconds"]) for r in stats["segments"])
        # O cabeçalho anuncia o codec e a resolução reais. A string CODECS é opcional.
        lines += [f"#EXT-X-STREAM-INF:BANDWIDTH={peak},AVERAGE-BANDWIDTH={avg},RESOLUTION={width}x{height}",
                  f"{title}/index.m3u8"]
        quality.append({"profile": title, "width": width, "height": height, "average_bandwidth_bps": avg,
                        "bandwidth_bps": peak})
        profiles[title] = stats
        print(title, avg, peak, flush=True)
    (adaptive/"master.m3u8").write_text("\n".join(lines)+"\n")
    fixed.parent.mkdir(parents=True)
    shutil.copytree(adaptive/"720p", fixed, copy_function=shutil.copy2)
    common = {"duration_seconds": DURATION, "segment_seconds": SEGMENT}
    catalog = [
        {"id": f"{1:032x}", "title": "Sintético 05.3 fixo", "stream_type": "fixed",
         "manifest_path": fixed_path + "/index.m3u8", "qualities": quality[-1:], **common},
        {"id": f"{2:032x}", "title": "Sintético 05.3 adaptativo", "stream_type": "adaptive",
         "manifest_path": master_path + "/master.m3u8", "qualities": quality, **common},
    ]
    manifest = {"schema": 1, "duration": DURATION, "segment_seconds": SEGMENT, "fps": FPS,
                "source": "lavfi testsrc2 em 1280x720", "audio": False, "catalog": catalog,
                "ffmpeg": execute("ffmpeg", "-version").splitlines()[0], "profiles": profiles,
                "objects": {str(path.relative_to(root/"public")): {
                    "bytes": path.stat().st_size, "sha256": sha256(path.read_bytes()).hexdigest()}
                    for path in sorted((root/"public").rglob("*")) if path.is_file()}}
    (root/"media-manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    (root/"catalog.json").write_text(json.dumps(catalog, indent=2) + "\n")
    (root/"catalog-state").write_text("ok")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    generate(parser.parse_args().path.resolve())
