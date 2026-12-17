"""Rodar no contêiner exclusivo com /probe em tmpfs pequeno."""

import asyncio
import errno
from pathlib import Path
import sys
from types import SimpleNamespace

from fastapi import HTTPException
from app.uploads import receive_upload


class SyntheticRequest:
    headers = {"content-type": "multipart/form-data; boundary=pressure"}

    async def stream(self):
        yield (b"--pressure\r\nContent-Disposition: form-data; name=\"file\"; "
               b"filename=\"dummy.mp4\"\r\n\r\n" + b"x" * 8192
               + b"\r\n--pressure--\r\n")


async def main():
    root = Path("/probe")
    mounts = Path("/proc/self/mountinfo").read_text().splitlines()
    assert any(line.split()[4] == "/probe" and " - tmpfs " in line for line in mounts)
    used = root / "fill"
    with used.open("wb") as output:
        try:
            for _ in range(256):
                output.write(b"\0" * 65536)
        except OSError as error:
            assert error.errno == errno.ENOSPC
            print("ENOSPC real observado ao escrever na tmpfs.")
        else:
            sys.exit("A tmpfs não chegou ao limite esperado.")
    source = root / "input.mp4"
    settings = SimpleNamespace(max_upload=16384, min_free=0, uploads=root, upload_timeout=5)
    try:
        await receive_upload(SyntheticRequest(), source, settings)
    except HTTPException as error:
        assert error.status_code == 507
        print("R08.1 PASSOU · upload em tmpfs cheia recusado com 507.")
    else:
        sys.exit("Upload aceito com filesystem cheio.")
    used.unlink()
    with source.open("wb") as writable:
        assert writable.write(b"novo") == 4
    print("Escrita retomada após liberar espaço na tmpfs.")


if __name__ == "__main__":
    asyncio.run(main())
