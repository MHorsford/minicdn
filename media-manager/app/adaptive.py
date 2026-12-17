"""Criação e inspeção dos masters HLS gerados pelo Manager."""

from fractions import Fraction
import json
import math
import re
import subprocess
import time

from .config import PROFILES
from .transcoder import (MediaError, MediaInterrupted, check_space, encode_hls,
                         playlist_segments, probe, remaining)

FPS = 30
TOLERANCE = 1 / FPS + 0.002
MASTER_HEADER = "#EXTM3U\n#EXT-X-VERSION:6\n#EXT-X-INDEPENDENT-SEGMENTS\n"
STREAM_INFO = re.compile(
    r'#EXT-X-STREAM-INF:BANDWIDTH=([1-9][0-9]*),AVERAGE-BANDWIDTH=([1-9][0-9]*),'
    r'RESOLUTION=([1-9][0-9]*)x([1-9][0-9]*),CODECS="(avc1\.[0-9a-f]{6}(?:,mp4a\.40\.2)?)"'
)


def eligible_profiles(width, height, maximum):
    profiles = []
    seen = set()
    for profile, (w, h, _) in PROFILES.items():
        ratio = min(1, Fraction(w, width), Fraction(h, height))
        raster = (int(width * ratio / 2) * 2, int(height * ratio / 2) * 2)
        if min(raster) >= 2 and raster not in seen:
            profiles.append(profile)
            seen.add(raster)
        if profile == maximum:
            break
    if len(profiles) < 2:
        raise MediaError("O modo adaptativo exige duas resoluções distintas sem ampliação.")
    return profiles


def peak_rate(sizes, durations, target):
    peak = 0
    for first in range(len(sizes)):
        total_bytes = seconds = 0
        for last in range(first, len(sizes)):
            seconds += durations[last]
            if seconds > 1.5 * target + 1e-6:
                break
            total_bytes += sizes[last]
            if seconds >= 0.5 * target - 1e-6:
                peak = max(peak, math.ceil(8 * total_bytes / seconds))
    if not peak:
        raise MediaError("Nenhuma janela de segmentos adequada para calcular o pico HLS.")
    return peak


def inspect_variant(root, profile):
    path = root / profile
    if path.is_symlink() or not path.is_dir():
        raise MediaError("Pasta de representação inválida.")
    entries, lines = playlist_segments(path)
    targets = [line.partition(":")[2] for line in lines if line.startswith("#EXT-X-TARGETDURATION:")]
    if (len(targets) != 1 or not targets[0].isdigit() or
            "#EXT-X-INDEPENDENT-SEGMENTS" not in lines):
        raise MediaError("Representação HLS sem duração alvo ou segmentos independentes.")
    target = int(targets[0])
    if (not 1 <= target <= 10 or lines.count("#EXT-X-PLAYLIST-TYPE:VOD") != 1 or
            lines.count("#EXT-X-INDEPENDENT-SEGMENTS") != 1 or lines.count("#EXT-X-ENDLIST") != 1 or
            any(line.startswith("#EXT-X-MEDIA-SEQUENCE:") and line != "#EXT-X-MEDIA-SEQUENCE:0"
                for line in lines)):
        raise MediaError("Campos da playlist de representação inválidos.")
    if (any(line.startswith("#EXT-X-PLAYLIST-TYPE:") and line != "#EXT-X-PLAYLIST-TYPE:VOD"
            for line in lines) or any(line.startswith("#EXT-X-INDEPENDENT-SEGMENTS") and
                                      line != "#EXT-X-INDEPENDENT-SEGMENTS" for line in lines)):
        raise MediaError("Playlist contém diretiva incompatível com VOD.")
    sizes = []
    durations = []
    referenced = {f"{profile}/index.m3u8"}
    for i, (segment, seconds) in enumerate(entries):
        if segment.name != f"segment{i:05d}.ts" or int(seconds + 0.5) > target:
            raise MediaError("Sequência ou duração inválida na representação.")
        sizes.append(segment.stat().st_size)
        durations.append(seconds)
        referenced.add(f"{profile}/{segment.name}")
    seconds = sum(durations)
    return {
        "profile": profile,
        "target_bitrate_kbps": PROFILES[profile][2] // 1000,
        "average_bandwidth_bps": math.ceil(sum(sizes) * 8 / seconds),
        "bandwidth_bps": peak_rate(sizes, durations, target),
        "segment_count": len(sizes),
        "duration_seconds": seconds,
        "bytes": sum(sizes) + (path / "index.m3u8").stat().st_size,
    }, durations, referenced


def boundaries(durations):
    result = [0.0]
    for duration in durations:
        result.append(result[-1] + duration)
    return result


def assert_aligned(first, second):
    if len(first) != len(second) or any(abs(a-b) > TOLERANCE for a, b in zip(first, second)):
        raise MediaError("Representações HLS desalinhadas.")


def media_probe(segment, arguments, settings, deadline, stopped):
    if stopped.is_set():
        raise MediaInterrupted("Inspeção ABR interrompida.")
    try:
        result = subprocess.run(
            ["ffprobe", "-v", "error", "-protocol_whitelist", "file", "-threads", str(settings.threads),
             *arguments, "-of", "json", str(segment)],
            check=True, capture_output=True, timeout=min(15, remaining(deadline)),
        )
        return json.loads(result.stdout)
    except (subprocess.SubprocessError, ValueError) as error:
        raise MediaError("Não foi possível inspecionar os segmentos ABR.") from error


def codec_and_raster(segment, settings, deadline, stopped):
    data = media_probe(segment, [
        "-show_data", "-show_entries", "stream=codec_type,codec_name,profile,extradata,width,height",
    ], settings, deadline, stopped)
    try:
        video, = [stream for stream in data["streams"] if stream["codec_type"] == "video"]
        audio = [stream for stream in data["streams"] if stream["codec_type"] == "audio"]
        if (video["codec_name"] != "h264" or len(audio) > 1 or
                (audio and (audio[0]["codec_name"], audio[0]["profile"]) != ("aac", "LC"))):
            raise ValueError
        # O SPS Annex B guarda profile_idc, as flags de compatibilidade e level_idc.
        extra = bytes.fromhex(" ".join(line.partition(": ")[2].split("  ", 1)[0]
                                       for line in video["extradata"].splitlines()))
        sps = re.search(rb"\x00\x00(?:\x00)?\x01\x67(.{3})", extra, re.S)
        codecs = "avc1." + sps[1].hex() + (",mp4a.40.2" if audio else "")
        return video["width"], video["height"], codecs
    except (KeyError, ValueError, TypeError) as error:
        raise MediaError("Codec HLS da representação inválido.") from error


def packet_boundaries(path, count, settings, deadline, stopped):
    timestamps = []
    for i in range(count):
        args = ["-select_streams", "v:0", "-show_packets", "-show_entries", "packet=pts_time,duration_time,flags"]
        if i < count - 1:
            args += ["-read_intervals", "%+#1"]
        data = media_probe(path / f"segment{i:05d}.ts", args, settings, deadline, stopped)
        try:
            packets = data["packets"]
            if not packets or "K" not in packets[0]["flags"]:
                raise ValueError
            timestamps.append(float(packets[0]["pts_time"]))
            if i == count - 1:
                timestamps.append(max(float(packet["pts_time"]) + float(packet["duration_time"])
                                      for packet in packets))
        except (KeyError, ValueError, IndexError) as error:
            raise MediaError("O segmento ABR não começa em quadro-chave válido.") from error
    if not all(math.isfinite(value) for value in timestamps):
        raise MediaError("Timestamp ABR inválido.")
    return timestamps


def format_stream(variant):
    return (f'#EXT-X-STREAM-INF:BANDWIDTH={variant["bandwidth_bps"]},'
            f'AVERAGE-BANDWIDTH={variant["average_bandwidth_bps"]},'
            f'RESOLUTION={variant["width"]}x{variant["height"]},CODECS="{variant["codecs"]}"\n'
            f'{variant["profile"]}/index.m3u8\n')


def inspect_adaptive(root):
    master = root / "master.m3u8"
    if master.is_symlink() or not master.is_file() or master.stat().st_size > 4096:
        raise MediaError("Manifesto master ausente ou inválido.")
    text = master.read_text(encoding="utf-8")
    lines = text.removeprefix(MASTER_HEADER).splitlines()
    if not text.startswith(MASTER_HEADER) or len(lines) not in (4, 6):
        raise MediaError("Manifesto master inválido.")
    variants = []
    referenced = {"master.m3u8"}
    baseline = None
    for index in range(0, len(lines), 2):
        profile, sep, name = lines[index+1].partition("/")
        match = STREAM_INFO.fullmatch(lines[index])
        if not sep or name != "index.m3u8" or profile not in PROFILES or not match:
            raise MediaError("Master contém representação não permitida.")
        variant, durations, paths = inspect_variant(root, profile)
        peak, average, width, height = map(int, match.groups()[:4])
        codecs = match[5]
        if ((peak, average) != (variant["bandwidth_bps"], variant["average_bandwidth_bps"]) or
                not 2 <= width <= PROFILES[profile][0] or not 2 <= height <= PROFILES[profile][1] or
                width % 2 or height % 2 or
                (variants and (PROFILES[profile][2] <= PROFILES[variants[-1]["profile"]][2] or
                              width * height <= variants[-1]["width"] * variants[-1]["height"] or
                              ("," in codecs) != ("," in variants[-1]["codecs"])))):
            raise MediaError("Metadados de representação inválidos ou repetidos.")
        current = boundaries(durations)
        if baseline is None:
            baseline = current
        else:
            assert_aligned(baseline, current)
        variant.update(width=width, height=height, codecs=codecs)
        variants.append(variant)
        referenced.update(paths)
    best = variants[-1]
    return {
        "duration": best["duration_seconds"], "width": best["width"], "height": best["height"],
        "bitrate": best["average_bandwidth_bps"], "segments": sum(v["segment_count"] for v in variants),
        "bytes": master.stat().st_size + sum(v["bytes"] for v in variants),
        "variants_json": json.dumps(variants, sort_keys=True, separators=(",", ":")),
    }, referenced


def transcode_adaptive(source, stage, row, settings, stopped, report):
    deadline = time.monotonic() + settings.process_timeout
    duration, source_width, source_height = probe(source, settings, deadline)
    profiles = eligible_profiles(source_width, source_height, row["profile"])
    check_space(stage, duration, profiles, settings)
    variants = []
    first_timestamps = None
    for i, profile in enumerate(profiles):
        directory = stage / profile
        directory.mkdir(mode=0o755)
        report(duration=duration, progress_seconds=i * duration / len(profiles),
               active_profile=profile, variant_number=i+1, variant_total=len(profiles), variant_seconds=0.0)

        def progress(progress_seconds):
            elapsed = min(progress_seconds, duration)
            report(variant_seconds=elapsed, progress_seconds=(i*duration + elapsed) / len(profiles))

        encode_hls(source, directory, {**row, "profile": profile}, settings, stopped, progress,
                   deadline, adaptive=True)
        variant, durations, _ = inspect_variant(stage, profile)
        if variant["duration_seconds"] > settings.max_duration + TOLERANCE:
            raise MediaError("Duração real acima do limite.")
        width, height, codecs = codec_and_raster(directory / "segment00000.ts", settings, deadline, stopped)
        if width > source_width or height > source_height:
            raise MediaError("A representação ultrapassa a resolução original.")
        timestamps = packet_boundaries(directory, len(durations), settings, deadline, stopped)
        assert_aligned(boundaries(durations), [value-timestamps[0] for value in timestamps])
        if first_timestamps is None:
            first_timestamps = timestamps
        else:
            assert_aligned(first_timestamps, timestamps)
        variant.update(width=width, height=height, codecs=codecs)
        variants.append(variant)

    (stage / "master.m3u8").write_text(MASTER_HEADER + "".join(map(format_stream, variants)), encoding="utf-8")
    remaining(deadline)
    meta, _ = inspect_adaptive(stage)
    return {**meta, "progress_seconds": None, "active_profile": None,
            "variant_number": None, "variant_total": None, "variant_seconds": None}
