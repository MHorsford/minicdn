import os
from pathlib import Path
from urllib.parse import urlsplit

MIB = 1024 * 1024
PROFILES = {
    "360p": (640, 360, 800_000),
    "480p": (854, 480, 1_400_000),
    "720p": (1280, 720, 2_500_000),
}
SEGMENT_TIMES = (2, 4, 6, 10)


def integer(name, default, minimum, maximum):
    value = int(os.getenv(name, default))
    if not minimum <= value <= maximum:
        raise ValueError(f"{name} deve estar entre {minimum} e {maximum}")
    return value


def origin_url(name, default):
    value = os.getenv(name, default).rstrip("/")
    parsed = urlsplit(value)
    if (parsed.scheme not in {"http", "https"} or not parsed.hostname or
            parsed.netloc != parsed.netloc.lower() or parsed.path or
            parsed.query or parsed.fragment or parsed.username is not None or
            any(c.isspace() or c in "\"'\\;{}" for c in value)):
        raise ValueError(f"{name} deve ser uma origem HTTP(S), com host e porta opcional")
    return value


class Settings:
    def __init__(self):
        self.user = os.getenv("ADMIN_USER", "admin")
        self.password = os.environ["ADMIN_PASSWORD"]
        if (not self.user.isascii() or not self.user or ":" in self.user or
                len(self.password) < 16 or not self.password.isascii()):
            raise ValueError("Use usuário ASCII e senha ASCII com pelo menos 16 caracteres")
        self.origin = origin_url("ORIGIN_URL", "http://127.0.0.1:8080")
        self.manager = origin_url("MANAGER_URL", "http://127.0.0.1:8083")
        if self.manager.startswith("https:") and not self.origin.startswith("https:"):
            raise ValueError("Configure Origin HTTPS para o painel HTTPS")
        self.max_upload = integer("MAX_UPLOAD_MIB", 256, 1, 2048) * MIB
        self.max_duration = integer("MAX_DURATION_SECONDS", 600, 1, 7200)
        self.min_free = integer("MIN_FREE_MIB", 512, 1, 100_000) * MIB
        self.threads = integer("FFMPEG_THREADS", 1, 1, 4)
        self.process_timeout = integer("PROCESS_TIMEOUT_SECONDS", 900, 5, 7200)
        self.upload_timeout = integer("UPLOAD_TIMEOUT_SECONDS", 300, 5, 7200)
        self.max_pending = integer("MAX_PENDING_JOBS", 4, 1, 20)
        integer("JOB_CONCURRENCY", 1, 1, 1)
        self.media = Path("/media")
        self.state = Path("/state")
        self.staging = self.media / "staging"
        self.videos = self.media / "public/videos"
        self.uploads = self.state / "uploads"
        self.database = self.state / "catalog.sqlite3"
