"""Sondas locais de payload limitado. Executado nos namespaces do laboratório."""
import argparse
import json
import socket
import struct
import time

PORT = 47510
COUNT = 2500
CAP = 2_800_000
SENTINEL = 2**32 - 1
PACKET = struct.Struct("!IQ")
PAYLOAD = b"\x00" * 244


def report(**data):
    print(json.dumps(data), flush=True)


def receive(kind, address):
    protocol = socket.SOCK_DGRAM if kind == "udp" else socket.SOCK_STREAM
    with socket.socket(socket.AF_INET, protocol) as receiver:
        receiver.settimeout(18)
        receiver.bind((address, PORT))
        if kind == "tcp":
            receiver.listen(1)
        report(ready=True)
        if kind == "udp":
            received = []
            while len(received) < COUNT + 4:
                raw = receiver.recv(1024)
                now = time.monotonic_ns()
                if len(raw) != PACKET.size + len(PAYLOAD):
                    continue
                seq, sent = PACKET.unpack_from(raw)
                if seq == SENTINEL:
                    break
                received.append([seq, sent, now])
            report(received=received, clock=time.get_clock_info("monotonic").implementation)
            return
        client, _ = receiver.accept()
        with client:
            client.settimeout(10)
            amount, first = 0, None
            while data := client.recv(32768):
                if first is None:
                    first = time.monotonic_ns()
                amount += len(data)
                if amount > CAP:
                    raise RuntimeError("Teto TCP de calibração excedido.")
            finish = time.monotonic_ns()
        report(received_bytes=amount, body_ns=finish-first if first is not None else None)


def send(kind, address, count):
    protocol = socket.SOCK_DGRAM if kind == "udp" else socket.SOCK_STREAM
    with socket.socket(socket.AF_INET, protocol) as client:
        client.settimeout(12)
        client.connect((address, PORT))
        if kind == "tcp":
            chunk = b"x" * 16000
            start = time.monotonic_ns()
            for _ in range(CAP // len(chunk)):
                client.sendall(chunk)
            client.shutdown(socket.SHUT_WR)
            # A confirmação de fim garante que a maior parte das retransmissões já foi contabilizada.
            client.recv(1)
            info = client.getsockopt(socket.IPPROTO_TCP, socket.TCP_INFO, 104)
            report(sent_bytes=CAP, total_ns=time.monotonic_ns()-start,
                   tcp_total_retrans=struct.unpack_from("=I", info, 100)[0] if len(info) == 104 else None)
            return
        sent_at = []
        start = time.monotonic()
        for seq in range(count):
            time.sleep(max(0, start + seq * .004 - time.monotonic()))
            now = time.monotonic_ns()
            client.send(PACKET.pack(seq, now) + PAYLOAD)
            sent_at.append(now)
        time.sleep(.25)
        for _ in range(3):
            try:
                client.send(PACKET.pack(SENTINEL, time.monotonic_ns()) + PAYLOAD)
            except ConnectionRefusedError:
                break  # O primeiro marcador pode ter encerrado o receptor.
            time.sleep(.02)
        report(sent=count, sent_ns=sent_at, payload_bytes=PACKET.size+len(PAYLOAD))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("send", "recv"))
    parser.add_argument("kind", choices=("udp", "tcp"))
    parser.add_argument("address", choices=("10.229.44.2", "10.229.44.3", "10.229.44.4",
                                           "10.229.44.6", "10.229.44.8"))
    parser.add_argument("--count", type=int, choices=(250, COUNT), default=250)
    args = parser.parse_args()
    if args.mode == "recv":
        receive(args.kind, args.address)
    else:
        send(args.kind, args.address, args.count)
