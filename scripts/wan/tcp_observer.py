"""Cabeçalhos TCP observados no namespace do Edge. Nenhum payload é persistido."""
import json
import signal
import socket
import struct
import time

def stop_observation(_signum, _frame):
    raise SystemExit(0)


signal.signal(signal.SIGTERM, stop_observation)
signal.signal(signal.SIGINT, stop_observation)
capture = socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.htons(0x0003))
print(json.dumps({"ready": True}), flush=True)
flows = {}
while True:
    frame, address = capture.recvfrom(65536)
    if address[0] != "eth0":
        continue
    if len(frame) < 54 or frame[12:14] != b"\x08\x00" or frame[23] != 6:
        continue
    off = 14 + (frame[14] & 15) * 4
    if len(frame) < off + 20:
        continue
    src, dst = struct.unpack_from("!HH", frame, off)
    if 443 not in (src, dst):
        continue
    inbound = src == 443
    ip = frame[26:30] if inbound else frame[30:34]
    port = dst if inbound else src
    flags = frame[off+13]
    if not inbound and flags & 2 and not flags & 16:
        flows.setdefault((ip, port), len(flows) + 1)
    flow = flows.get((ip,port))
    if not flow:
        continue
    total = struct.unpack_from("!H", frame, 16)[0]
    length = max(0, total - (off-14) - (frame[off+12] >> 4) * 4)
    if length or flags & 7:
        print(json.dumps({"utc_ns":time.time_ns(), "flow":flow, "direction":"rx" if inbound else "tx",
                          "syn":bool(flags & 2), "fin":bool(flags & 1), "rst":bool(flags & 4),
                          "tcp_data_bytes":length}), flush=True)
