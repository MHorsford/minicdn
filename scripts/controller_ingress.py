"""Encaminha TCP do loopback Docker a portas fixas da bridge interna."""
import asyncio
import os
import signal

TARGETS = {
    8090: ("10.229.44.7", 8000),       # Portal e plano de controle
    47080: ("10.229.44.2", 80),        # Origin
    47089: ("10.229.44.5", 8000),      # Catálogo
    47181: ("10.229.44.3", 80),        # Edge 01
    47182: ("10.229.44.4", 80),        # Edge 02
}
if os.getenv("EXPERIMENT_WAN") == "1":
    TARGETS[47089] = TARGETS[47080]
    TARGETS[47081] = ("10.229.44.2", 8443)  # TLS direto, sem cache
CAPACITY = 64


async def copy(reader, writer):
    while chunk := await asyncio.wait_for(reader.read(64 * 1024), 35):
        writer.write(chunk)
        await asyncio.wait_for(writer.drain(), 10)
    if writer.can_write_eof():
        writer.write_eof()


async def forward(reader, writer, target):
    upstream = None
    streams = []
    try:
        source, upstream = await asyncio.wait_for(asyncio.open_connection(*target), 2)
        streams = [asyncio.create_task(copy(reader, upstream)), asyncio.create_task(copy(source, writer))]
        await asyncio.gather(*streams)
    except (OSError, TimeoutError):
        pass
    finally:
        for task in streams:
            task.cancel()
        await asyncio.gather(*streams, return_exceptions=True)
        for stream in (upstream, writer):
            if stream:
                stream.close()
                try:
                    await asyncio.wait_for(stream.wait_closed(), 1)
                except (OSError, TimeoutError):
                    pass


async def main():
    loop = asyncio.get_running_loop()
    stop = asyncio.Event()
    active = set()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)

    def accept(reader, writer, target):
        if len(active) >= CAPACITY or stop.is_set():
            writer.close()
            return
        task = asyncio.create_task(forward(reader, writer, target))
        active.add(task)
        task.add_done_callback(active.discard)

    servers = []
    try:
        for port, target in TARGETS.items():
            servers.append(await asyncio.start_server(
                lambda reader, writer, target=target: accept(reader, writer, target),
                "10.229.45.2", port,
            ))
        await stop.wait()
    finally:
        for server in servers:
            server.close()
        for task in active.copy():
            task.cancel()
        await asyncio.gather(*(server.wait_closed() for server in servers), *active, return_exceptions=True)


if __name__ == "__main__":
    asyncio.run(main())
