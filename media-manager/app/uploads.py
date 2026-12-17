import asyncio
import shutil

from fastapi import HTTPException
from python_multipart import MultipartParser
from python_multipart.exceptions import MultipartParseError
from python_multipart.multipart import parse_options_header
from starlette.requests import ClientDisconnect

from .config import PROFILES, SEGMENT_TIMES
from .covers import FORMATS, LIMIT


class UploadParts:
    def __init__(self, output, settings):
        self.output = output
        self.settings = settings
        self.file_bytes = 0
        self.cover = bytearray()
        self.cover_mime = None
        self.values = {}
        self.seen = set()
        self.finished = False
        self.begin_part()

    def begin_part(self):
        self.name = ""
        self.headers = {}
        self.header_name = bytearray()
        self.header_value = bytearray()
        self.header_bytes = 0
        self.value = bytearray()

    def header_data(self, target, data, start, end):
        self.header_bytes += end - start
        if self.header_bytes > 8192:
            raise HTTPException(400, "Cabeçalho de formulário muito grande.")
        target.extend(data[start:end])

    def end_header(self):
        self.headers[bytes(self.header_name).lower()] = bytes(self.header_value)
        self.header_name.clear()
        self.header_value.clear()

    def end_headers(self):
        disposition, attributes = parse_options_header(self.headers.get(b"content-disposition", b""))
        name = attributes.get(b"name", b"").decode("ascii", errors="replace")
        if (disposition != b"form-data" or name in self.seen or
                name not in {"title", "profile", "segment_seconds", "stream_type", "file", "cover"} or
                (name in {"file", "cover"}) != (b"filename" in attributes)):
            raise HTTPException(400, "Envie um arquivo e os campos do formulário uma única vez.")
        if name == "cover":
            self.cover_mime = self.headers.get(b"content-type", b"").decode("ascii", errors="replace").lower()
        self.name = name
        self.seen.add(name)

    def part_data(self, data, start, end):
        size = end - start
        if self.name == "file":
            self.file_bytes += size
            if self.file_bytes > self.settings.max_upload:
                raise HTTPException(413, "O arquivo excede o limite configurado.")
            if shutil.disk_usage(self.settings.uploads).free < self.settings.min_free + size:
                raise HTTPException(507, "Espaço insuficiente para receber o arquivo.")
            if self.output.write(memoryview(data)[start:end]) != size:
                raise HTTPException(507, "Escrita incompleta do upload. Confira o disco.")
        elif self.name == "cover":
            if self.cover_mime not in FORMATS:
                raise HTTPException(415, "Use uma capa JPEG, PNG ou WebP.")
            if len(self.cover) + size > LIMIT:
                raise HTTPException(413, "A capa deve ter até 3 MiB.")
            self.cover.extend(data[start:end])
        else:
            if len(self.value) + size > 512:
                raise HTTPException(400, "Campo do formulário muito longo.")
            self.value.extend(data[start:end])

    def end_part(self):
        if self.name not in {"file", "cover"}:
            self.values[self.name] = self.value.decode("utf-8").strip()

    def end(self):
        self.finished = True

    def callbacks(self):
        return {
            "on_part_begin": self.begin_part,
            "on_header_field": lambda data, start, end: self.header_data(self.header_name, data, start, end),
            "on_header_value": lambda data, start, end: self.header_data(self.header_value, data, start, end),
            "on_header_end": self.end_header,
            "on_headers_finished": self.end_headers,
            "on_part_data": self.part_data,
            "on_part_end": self.end_part,
            "on_end": self.end,
        }


async def receive_upload(request, path, settings):
    content_type, options = parse_options_header(request.headers.get("content-type", ""))
    boundary = options.get(b"boundary", b"")
    if content_type != b"multipart/form-data" or not 1 <= len(boundary) <= 70:
        raise HTTPException(415, "Envie um formulário multipart com um vídeo MP4.")
    body_limit = settings.max_upload + LIMIT + 64 * 1024
    content_length = request.headers.get("content-length")
    if content_length is not None and (not content_length.isdecimal() or len(content_length) > 12):
        raise HTTPException(400, "Comprimento da requisição inválido.")
    if content_length is not None and int(content_length) > body_limit:
        raise HTTPException(413, "O arquivo excede o limite configurado.")

    try:
        async with asyncio.timeout(settings.upload_timeout):
            with path.open("xb", buffering=0) as output:
                parts = UploadParts(output, settings)
                parser = MultipartParser(boundary, parts.callbacks())
                received = 0
                async for chunk in request.stream():
                    received += len(chunk)
                    if received > body_limit:
                        raise HTTPException(413, "O formulário excede o limite configurado.")
                    parser.write(chunk)
                parser.finalize()
    except TimeoutError as error:
        raise HTTPException(408, "Tempo de upload esgotado.") from error
    except (ClientDisconnect, MultipartParseError, UnicodeError) as error:
        raise HTTPException(400, "Upload incompleto ou formulário inválido.") from error
    except OSError as error:
        raise HTTPException(507, "Erro ao gravar o upload. Confira o disco.") from error

    if not parts.finished or parts.file_bytes == 0:
        raise HTTPException(400, "O upload está incompleto ou o arquivo está vazio.")
    title = parts.values.get("title", "")
    profile = parts.values.get("profile", "720p")
    segment = parts.values.get("segment_seconds", "2")
    stream_type = parts.values.get("stream_type", "fixed")
    if (not 1 <= len(title) <= 120 or not title.isprintable() or profile not in PROFILES or
            stream_type not in {"fixed", "adaptive"} or
            segment not in {str(value) for value in SEGMENT_TIMES}):
        raise HTTPException(422, "Verifique o título, a resolução e a duração dos segmentos.")
    return ({"title": title, "profile": profile, "segment_seconds": int(segment),
             "stream_type": stream_type}, bytes(parts.cover), parts.cover_mime)
