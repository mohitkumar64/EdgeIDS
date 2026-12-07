"""Send a bounded UDP exchange between an upstream laptop and an EdgeIDS client."""
import argparse
import ipaddress
import secrets
import socket
import time
from threading import Thread
from types import SimpleNamespace

PORT = 7012
PREFIX = b"EIDdemo"
SIZES = (12, 32, 128, 512)
EXCHANGES = 60


def serve(sock, limit=None):
    # Reply only to demo requests, always with the same number of bytes.
    replies = 0
    while limit is None or replies < limit:
        message, peer = sock.recvfrom(1024)
        if len(message) in SIZES and message.startswith(PREFIX):
            sock.sendto(message, peer)
            replies += 1


def exchange(host, port, size, record=None):
    received = 0
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.connect((host, port))
        sock.settimeout(0.4)
        nonce = secrets.token_bytes(4)
        for i in range(EXCHANGES):
            message = (PREFIX + nonce + bytes([i])).ljust(size, b".")
            sock.send(message)
            if record:
                record("out", sock, size)
            try:
                if sock.recv(1024) == message:
                    received += 1
                    if record:
                        record("in", sock, size)
            except (TimeoutError, ConnectionRefusedError):
                pass
            time.sleep(.02)
            if (i+1) % 10 == 0:
                print(f"{i+1} requests, {received} matching replies", flush=True)
    return received


def check():
    from live_model import BinaryModel, Extractor
    model = BinaryModel()
    for size in SIZES:
        extractor = Extractor()
        rows = []

        def record(direction, sock, length):
            local, sport = sock.getsockname()
            remote, dport = sock.getpeername()
            if direction == "in":
                local, remote, sport, dport = remote, local, dport, sport
            # Reconstruct ordinary IPv4/UDP metadata from application observations.
            _, row = extractor.add(SimpleNamespace(mac="demo", direction=direction,
                src=local, dst=remote, sport=sport, dport=dport, proto=17, flags=0,
                size=28+length, header=20, ttl=64, us=time.monotonic_ns()//1000))
            if row is not None:
                rows.append(row)

        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as server:
            server.bind(("127.0.0.1", 0))
            worker = Thread(target=serve, args=(server, EXCHANGES), daemon=True)
            worker.start()
            count = exchange(*server.getsockname(), size, record)
            if count != EXCHANGES:
                raise RuntimeError("Incomplete loopback exchange")
            worker.join(timeout=2)
        windows = [model.score(row) for row in rows]
        above = [score >= .95 for score in windows]
        streak = longest = 0
        for hit in above:
            streak = streak+1 if hit else 0
            longest = max(streak, longest)
        print(f"{size} bytes: {sum(above)}/{len(windows)} windows >= 0.950; "
              f"longest streak {longest}; range {min(windows):.3f}–{max(windows):.3f}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    server = modes.add_parser("serve")
    server.add_argument("bind_ip", type=ipaddress.IPv4Address, help="This laptop's upstream LAN address")
    client = modes.add_parser("receive")
    client.add_argument("server_ip", type=ipaddress.IPv4Address)
    client.add_argument("--size", type=int, choices=SIZES, default=12)
    modes.add_parser("check")
    args = parser.parse_args()
    if args.mode == "check":
        check()
    elif args.mode == "serve":
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.bind((str(args.bind_ip), PORT))
            print(f"Waiting for demo client on {args.bind_ip}:{PORT}", flush=True)
            serve(sock)
    else:
        exchange(str(args.server_ip), PORT, args.size)
