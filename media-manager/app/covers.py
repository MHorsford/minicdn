"""Capas opcionais guardadas junto da versão publicada, fora do HLS."""
import stat
import subprocess

NAME = "cover.jpg"
LIMIT = 3 * 1024 * 1024
FORMATS = {"image/jpeg": "mjpeg", "image/png": "png", "image/webp": "webp"}


class CoverError(ValueError):
    pass


def revision(directory):
    try:
        info = (directory / NAME).lstat()
    except FileNotFoundError:
        return None
    if stat.S_ISREG(info.st_mode) and 0 < info.st_size <= LIMIT:
        return f"{info.st_mtime_ns:x}"
    return None


def public_path(row, videos):
    version = videos / row["id"] / row["version"]
    token = revision(version)
    return f"/videos/{row['id']}/{row['version']}/{NAME}?v={token}" if token else None


def normalize(data, mime):
    codec = FORMATS[mime]
    try:
        result = subprocess.run(
            ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-filter_threads", "1", "-protocol_whitelist", "pipe",
             "-f", "image2pipe", "-c:v", codec, "-threads", "1", "-max_pixels", "16777216",
             "-i", "pipe:0", "-map", "0:v:0", "-frames:v", "1",
             "-vf", "scale=w='min(iw,960)':h='min(ih,540)':force_original_aspect_ratio=decrease:force_divisible_by=2",
             "-c:v", "mjpeg", "-threads", "1", "-q:v", "3", "-map_metadata", "-1",
             "-f", "image2pipe", "pipe:1"],
            input=data, capture_output=True, timeout=12,
        )
    except subprocess.TimeoutExpired as error:
        raise CoverError("Tempo de processamento da capa esgotado.") from error
    if result.returncode or not result.stdout.startswith(bytes.fromhex("ffd8ff")) or len(result.stdout) > LIMIT:
        raise CoverError("A capa não pôde ser lida. Use uma imagem JPEG, PNG ou WebP válida.")
    return result.stdout
