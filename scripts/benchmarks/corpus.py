"""Corpus próprio para a 04.7. Execute e finalize antes de iniciar medições."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from threading import Event
from types import SimpleNamespace

VERSION = f"{47:032x}"
SIGNALS = {
    1: ("estatico", "smptebars=size=1280x720:rate=24"),
    2: ("movimento", "testsrc2=size=1280x720:rate=24"),
    3: ("movimento-e-rolagem", "testsrc2=size=1280x720:rate=24,scroll=horizontal=0.05:vertical=0.03"),
}
DURATION = 12
CONFIG = SimpleNamespace(threads=1, process_timeout=100, min_free=0, max_duration=30)


def source(path, signal):
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin",
                    "-f", "lavfi", "-i", signal, "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000",
                    "-t", str(DURATION), "-c:v", "libx264", "-threads:v", "1", "-filter_threads", "1",
                    "-preset", "ultrafast", "-crf", "18", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", str(path)], check=True, timeout=75)


def digest(path):
    with path.open("rb") as data:
        return sha256(data.read()).hexdigest()


def make(root):
    from app.adaptive import transcode_adaptive
    from app.transcoder import transcode

    root.mkdir(mode=0o755)
    catalog, entries = [], []
    generated = {}
    for ordinal in (1, 2, 3, 4):
        signal_name, signal = SIGNALS[min(ordinal, 2) if ordinal == 4 else ordinal]
        mid = f"{ordinal:032x}"
        adaptive = ordinal == 4
        stream_type = "adaptive" if adaptive else "fixed"
        if signal not in generated:
            generated[signal] = root / f"source-{ordinal}.mp4"
            source(generated[signal], signal)
        url = f"/videos/{mid}/{VERSION}"
        stage = root / "public" / url.lstrip("/")
        stage.mkdir(parents=True)
        encode = transcode_adaptive if adaptive else transcode
        meta = encode(generated[signal], stage, {"profile": "720p", "segment_seconds": 6},
                      CONFIG, Event(), lambda **values: None)
        qualities = json.loads(meta["variants_json"]) if adaptive else [
            {"profile": "fixed", "width": meta["width"], "height": meta["height"],
             "average_bandwidth_bps": meta["bitrate"]}]
        for quality in qualities:
            profile = quality["profile"]
            directory = stage if profile == "fixed" else stage / profile
            segments = sorted(directory.glob("segment*.ts"))
            assert segments
            playlist = (directory/"index.m3u8").read_text().splitlines()
            quality["segment_durations_s"] = [float(line[8:].rstrip(",")) for line in playlist
                                               if line.startswith("#EXTINF:")]
            quality["segment_count"] = len(segments)
            quality["codecs_observed"] = json.loads(subprocess.check_output([
                "ffprobe", "-v", "error", "-show_entries", "stream=codec_name,codec_type,width,height",
                "-of", "json", str(segments[0])], timeout=10))["streams"]
        item = {"id": mid, "title": signal_name + (" ABR" if adaptive else ""), "stream_type": stream_type,
                "duration_seconds": meta["duration"], "segment_seconds": 6,
                "manifest_path": url + ("/master.m3u8" if adaptive else "/index.m3u8"), "qualities": qualities}
        catalog.append(item)
        entries.append({"publication": item, "filter": signal, "source_sha256": digest(generated[signal])})
    objects = {"/" + path.relative_to(root/"public").as_posix(): {"bytes": path.stat().st_size, "sha256": digest(path)}
               for path in sorted((root/"public").rglob("*")) if path.is_file()}
    manifest = {"version": VERSION, "source_seconds": DURATION, "fps": 24,
                "ffmpeg": subprocess.check_output(["ffmpeg", "-version"], text=True).splitlines()[0],
                "publications": entries, "objects": objects}
    (root/"catalog.json").write_text(json.dumps(catalog))
    (root/"catalog-state").write_text("ok")
    (root/"media-manifest.json").write_text(json.dumps(manifest, indent=2)+"\n")
    for file in generated.values():
        file.unlink()  # Somente fontes geradas nesta área exclusiva.


if __name__ == "__main__":
    make(Path(sys.argv[1]).resolve())
