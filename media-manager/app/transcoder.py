import json
import math
import os
import re
import selectors
import shutil
import subprocess
import time

from .config import MIB, PROFILES

SEGMENT = re.compile(r"segment[0-9]{5}\.ts")
DIAGNOSTIC_MARKERS = {
    b"invalid data found": "dados inválidos",
    b"error while decoding": "erro de decodificação",
    b"invalid nal unit": "unidade de vídeo inválida",
    b"no space left on device": "disco sem espaço",
}
STDERR_LIMIT = 4096
INPUT_OPTIONS = ["-protocol_whitelist", "file", "-f", "mov", "-enable_drefs", "0",
                 "-use_absolute_path", "0"]


class MediaError(Exception):
    pass


class MediaInterrupted(MediaError):
    pass


def probe(source, settings, deadline):
    command = ["ffprobe", "-v", "error", *INPUT_OPTIONS, "-threads", str(settings.threads),
               "-select_streams", "v", "-show_entries",
               "format=duration:format_tags=major_brand:stream=width,height:stream_disposition=attached_pic:stream_side_data=rotation",
               "-of", "json", str(source)]
    timeout = min(remaining(deadline), 30)
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as process:
        try:
            output, _ = process.communicate(timeout=timeout)
        except subprocess.TimeoutExpired as error:
            process.kill()
            process.communicate()
            raise MediaError("Tempo de inspeção do vídeo esgotado.") from error
        if process.returncode:
            raise MediaError("Arquivo MP4 inválido ou ilegível.")
    try:
        info = json.loads(output)
        duration = float(info["format"]["duration"])
        brand = info["format"]["tags"]["major_brand"]
        videos = [stream for stream in info["streams"]
                  if not stream["disposition"]["attached_pic"]]
        if brand == "qt  " or not videos or not math.isfinite(duration) or duration <= 0:
            raise ValueError("invalid video")
        for video in videos:
            width, height = video["width"], video["height"]
            if min(width, height) < 2 or max(width, height) > 4096 or width * height > 4096 * 2160:
                raise MediaError("Resolução de entrada fora do limite (até 4096 × 2160 pixels em área).")
    except (KeyError, TypeError, ValueError) as error:
        raise MediaError("Envie um MP4 legível com pelo menos uma faixa de vídeo.") from error
    if duration > settings.max_duration:
        raise MediaError(f"O vídeo ultrapassa {settings.max_duration} segundos.")
    video = videos[0]
    width, height = video["width"], video["height"]
    rotation = next((item["rotation"] for item in video.get("side_data_list", [])
                     if "rotation" in item), 0)
    if rotation % 180 == 90:
        width, height = height, width
    return duration, width, height


def remaining(deadline):
    seconds = deadline - time.monotonic()
    if seconds <= 0:
        raise MediaError("Tempo de conversão esgotado.")
    return seconds


def playlist_segments(directory):
    playlist = directory / "index.m3u8"
    if playlist.is_symlink() or not playlist.is_file():
        raise MediaError("Manifesto HLS inválido.")
    lines = playlist.read_text(encoding="utf-8").splitlines()
    if (not lines or lines[0] != "#EXTM3U" or "#EXT-X-PLAYLIST-TYPE:VOD" not in lines
            or lines[-1] != "#EXT-X-ENDLIST"):
        raise MediaError("O manifesto HLS ficou incompleto.")
    durations = []
    segments = []
    pending_duration = None
    for line in lines[1:]:
        if line.startswith("#EXTINF:"):
            if pending_duration is not None:
                raise MediaError("Segmento ausente no manifesto HLS.")
            try:
                pending_duration = float(line[8:].partition(",")[0])
            except ValueError as error:
                raise MediaError("Duração inválida no manifesto HLS.") from error
            if not math.isfinite(pending_duration) or pending_duration <= 0:
                raise MediaError("Duração inválida no manifesto HLS.")
        elif not line or line.startswith(("#EXT-X-VERSION:", "#EXT-X-TARGETDURATION:",
                                          "#EXT-X-MEDIA-SEQUENCE:", "#EXT-X-PLAYLIST-TYPE:",
                                          "#EXT-X-INDEPENDENT-SEGMENTS", "#EXT-X-ENDLIST")):
            continue
        else:
            if not SEGMENT.fullmatch(line) or pending_duration is None:
                raise MediaError("Manifesto HLS contém referência inválida.")
            segment = directory / line
            if segment.is_symlink() or not segment.is_file() or segment.stat().st_size == 0:
                raise MediaError("Segmento ausente ou vazio no manifesto HLS.")
            segments.append(segment)
            durations.append(pending_duration)
            pending_duration = None
    if not segments or len(set(segments)) != len(segments) or pending_duration is not None:
        raise MediaError("A lista de segmentos HLS está incompleta ou duplicada.")
    return list(zip(segments, durations)), lines


def inspect_hls(directory):
    items, _ = playlist_segments(directory)
    duration = sum(seconds for _, seconds in items)
    segment_bytes = sum(segment.stat().st_size for segment, _ in items)
    meta = {"duration": duration, "segments": len(items),
            "bitrate": round(segment_bytes * 8 / duration),
            "bytes": segment_bytes + (directory / "index.m3u8").stat().st_size}
    return meta, {segment.name for segment, _ in items}


def ffmpeg_command(source, stage, row, settings, adaptive=False):
    width, height, bitrate = PROFILES[row["profile"]]
    seconds = row["segment_seconds"]
    threads = str(settings.threads)
    filters = (f"scale=w='min(iw,{width})':h='min(ih,{height})':"
               "force_original_aspect_ratio=decrease:force_divisible_by=2,fps=30")
    # O FFmpeg normaliza a origem temporal em comum para preservar diferenças entre áudio e vídeo.
    adaptive_options = ["-bf", "0", "-profile:a", "aac_low", "-threads:a", threads] if adaptive else []
    return [
        "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-xerror",
        "-progress", "pipe:1", "-stats_period", "0.5",
        *INPUT_OPTIONS, "-threads", threads, "-filter_threads", threads,
        "-i", str(source), "-map", "0:V:0", "-map", "0:a:0?",
        "-map_metadata", "-1", "-map_chapters", "-1",
        "-vf", filters, *adaptive_options,
        "-c:v", "libx264", "-threads:v", threads, "-pix_fmt", "yuv420p",
        "-preset", "fast", "-b:v", str(bitrate), "-maxrate", str(bitrate),
        "-bufsize", str(2 * bitrate), "-g", str(seconds * 30), "-sc_threshold", "0",
        "-force_key_frames", f"expr:gte(t,n_forced*{seconds})",
        "-c:a", "aac", "-b:a", "128k", "-ac", "2",
        "-t", str(settings.max_duration + 1),
        "-f", "hls", "-hls_time", str(seconds), "-hls_playlist_type", "vod",
        "-hls_flags", "independent_segments",
        "-hls_segment_filename", str(stage / "segment%05d.ts"), str(stage / "index.m3u8"),
    ]


def check_space(stage, duration, profiles, settings):
    rate = sum(PROFILES[profile][2] + 128_000 for profile in profiles)
    estimate = math.ceil(duration * rate / 8 * 1.25) + len(profiles) * 8 * MIB
    if shutil.disk_usage(stage).free < settings.min_free + estimate:
        raise MediaError("Espaço insuficiente para converter o vídeo.")


def encode_hls(source, stage, row, settings, stopped, report, deadline, adaptive=False):
    remaining(deadline)
    output_buffer = b""
    stderr_sample = bytearray()
    with subprocess.Popen(ffmpeg_command(source, stage, row, settings, adaptive),
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE) as process:
        try:
            with selectors.DefaultSelector() as streams:
                streams.register(process.stdout, selectors.EVENT_READ)
                streams.register(process.stderr, selectors.EVENT_READ)
                while streams.get_map():
                    if stopped.is_set():
                        raise MediaInterrupted("Conversão interrompida pela parada do serviço. Envie o original novamente.")
                    if time.monotonic() >= deadline:
                        raise MediaError("Tempo de conversão esgotado.")
                    if shutil.disk_usage(stage).free < settings.min_free:
                        raise MediaError("Conversão interrompida para preservar espaço em disco.")
                    for key, _ in streams.select(timeout=0.25):
                        data = os.read(key.fd, 4096)
                        if not data:
                            streams.unregister(key.fileobj)
                        elif key.fileobj is process.stderr:
                            # Drena o pipe inteiro e retém somente o primeiro bloco de diagnóstico.
                            stderr_sample.extend(data[:STDERR_LIMIT - len(stderr_sample)])
                        else:
                            lines = (output_buffer + data).split(b"\n")
                            output_buffer = lines.pop()[-4096:]
                            for line in lines:
                                if line.startswith(b"out_time_us=") and line[12:].isdigit():
                                    report(progress_seconds=int(line[12:]) / 1_000_000)
            code = process.wait(timeout=max(0.1, deadline - time.monotonic()))
            if code < 0:
                raise MediaInterrupted("Processo FFmpeg interrompido. Envie o original novamente.")
            if code:
                sample = stderr_sample.lower()
                hints = [label for marker, label in DIAGNOSTIC_MARKERS.items() if marker in sample]
                summary = ", ".join(hints) or "sem categoria de diagnóstico reconhecida"
                raise MediaError(f"O FFmpeg não conseguiu converter o vídeo "
                                 f"(código {code}, {summary}).")
        except subprocess.TimeoutExpired as error:
            raise MediaError("Tempo de conversão esgotado.") from error
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()


def transcode(source, stage, row, settings, stopped, report):
    deadline = time.monotonic() + settings.process_timeout
    duration, _, _ = probe(source, settings, deadline)
    report(duration=duration, progress_seconds=0.0)
    check_space(stage, duration, [row["profile"]], settings)
    encode_hls(source, stage, row, settings, stopped, report, deadline)
    meta, _ = inspect_hls(stage)
    if meta["duration"] > settings.max_duration + 1 / 30:
        raise MediaError("A duração real do vídeo ultrapassa o limite.")
    try:
        result = subprocess.run(
            ["ffprobe", "-v", "error", "-protocol_whitelist", "file", "-threads",
             str(settings.threads), "-select_streams", "v:0", "-show_entries",
             "stream=width,height", "-of", "csv=p=0", str(stage / "segment00000.ts")],
            timeout=min(15, remaining(deadline)), capture_output=True, check=True, text=True,
        )
        width, height = map(int, result.stdout.splitlines()[0].split(",")[:2])
    except (subprocess.SubprocessError, ValueError, IndexError) as error:
        raise MediaError("Não foi possível ler a resolução do resultado HLS.") from error
    return {**meta, "width": width, "height": height, "progress_seconds": None}
