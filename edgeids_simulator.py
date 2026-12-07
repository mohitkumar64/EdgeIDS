"""Independent EdgeIDS traffic demo. Standard Python 3.9+, no backend credentials.

Windows: py edgeids_simulator.py laptop 192.168.1.11
Android (Termux): python edgeids_simulator.py phone 192.168.1.11
"""
import argparse
import asyncio
from contextlib import AsyncExitStack
import hmac
import ipaddress
import json
import secrets
import socket
import time

UDP = 7012
CONTROL = 7013
SERVICES = range(7020, 7025)
CASES = {
    "udp": "Small UDP messages (12 bytes)",
    "ports": "Port-scan pattern (5 demo services)",
    "tcp": "TCP message burst (one connection)",
    "baseline": "Comparison: 512-byte UDP",
}


class Lab:
    def __init__(self):
        self.pin = secrets.token_hex(4)
        self.last_seen = 0
        self.run = None
        self.peer = None
        self.client_id = None

    def start(self, case):
        if self.run and not self.run["done"]:
            return
        self.run = dict(id=secrets.token_hex(4), case=case, received=0, sent=0,
                        done=False, result="Waiting for phone")

    async def control(self, reader, writer):
        peer = writer.get_extra_info("peername")[0]
        try:
            msg = json.loads(await asyncio.wait_for(reader.readline(), 2))
            if not hmac.compare_digest(str(msg["pin"]), self.pin):
                response = {"error": "Wrong pairing code"}
            elif self.client_id and msg["client"] != self.client_id:
                response = {"error": "Another phone is paired. Restart the laptop app to pair again."}
            else:
                self.client_id, self.peer = msg["client"], peer
                self.last_seen = time.monotonic()
                r = self.run
                if r and msg.get("finished") == r["id"]:
                    r.update(done=True, result=f"Phone sent {int(msg['sent'])} · received {int(msg['replies'])} replies")
                response = {"job": None}
                if r and not r["done"]:
                    response["job"] = {"id":r["id"], "case":r["case"]}
                    r["result"] = "Running · waiting for the phone’s final count"
            writer.write(json.dumps(response).encode()+b"\n")
            await writer.drain()
        except (OSError, ValueError, KeyError, asyncio.TimeoutError):
            pass
        finally:
            writer.close()

    def allowed(self, peer, token):
        r = self.run
        return r and not r["done"] and peer == self.peer and token == bytes.fromhex(r["id"])

    async def service(self, reader, writer):
        try:
            token = await asyncio.wait_for(reader.readexactly(4), 2)
            if not self.allowed(writer.get_extra_info("peername")[0], token):
                return
            r = self.run
            if r["case"] not in ("ports", "tcp"):
                return
            for _ in range(1 if r["case"] == "ports" else 40):
                message = await asyncio.wait_for(reader.readexactly(32), 2)
                if self.run is not r or r["done"]:
                    break
                r["received"] += 1
                writer.write(message)
                await writer.drain()
                r["sent"] += 1
        except (OSError, asyncio.IncompleteReadError, asyncio.TimeoutError):
            pass
        finally:
            writer.close()


class Echo(asyncio.DatagramProtocol):
    def __init__(self, lab):
        self.lab = lab

    def connection_made(self, transport):
        self.transport = transport

    def datagram_received(self, data, addr):
        r = self.lab.run
        if not r or not data.startswith(b"EIDdemo") or not self.lab.allowed(addr[0], data[7:11]):
            return
        size = {"udp":12, "baseline":512}.get(r["case"])
        if len(data) == size and r["received"] < 60:
            r["received"] += 1
            self.transport.sendto(data, addr)
            r["sent"] += 1


async def laptop(host):
    import tkinter as tk
    from tkinter import ttk

    lab = Lab()
    async with AsyncExitStack() as stack:
        for port in [CONTROL, *SERVICES]:
            handler = lab.control if port == CONTROL else lab.service
            await stack.enter_async_context(await asyncio.start_server(handler, host, port, limit=2048))
        transport, _ = await asyncio.get_running_loop().create_datagram_endpoint(
            lambda: Echo(lab), local_addr=(host, UDP))
        stack.callback(transport.close)
        root = tk.Tk()
        root.title("EdgeIDS · Traffic simulator")
        frame = ttk.Frame(root, padding=20)
        frame.pack(fill="both", expand=True)
        header = ttk.Frame(frame)
        header.pack(fill="x")
        ttk.Label(header, text="Traffic simulator", font=("Arial", 20, "bold")).pack(side="left")
        def clear_stats():
            if lab.run and lab.run["done"]:
                lab.run = None
        clear_button = ttk.Button(header, text="Clear stats", command=clear_stats)
        clear_button.pack(side="right")
        ttk.Label(frame, text=f"Laptop {host}   ·   Pairing code {lab.pin}").pack(anchor="w", pady=6)
        status = ttk.Label(frame)
        status.pack(anchor="w", pady=5)
        buttons = []
        for case, label in CASES.items():
            button = ttk.Button(frame, text=label, command=lambda c=case:lab.start(c))
            button.pack(fill="x", pady=2)
            buttons.append(button)
        counts = ttk.Label(frame, justify="left")
        counts.pack(anchor="w", pady=10)
        closed = False
        def close():
            nonlocal closed
            closed = True
        root.protocol("WM_DELETE_WINDOW", close)
        while not closed:
            online = lab.last_seen and time.monotonic()-lab.last_seen < 4
            r = lab.run
            status.configure(text="Phone paired" if online else "Waiting for phone check-in")
            for button in buttons:
                button.configure(state="normal" if online and (not r or r["done"]) else "disabled")
            clear_button.configure(state="normal" if r and r["done"] else "disabled")
            if r:
                counts.configure(text=f"{CASES[r['case']]}\nLaptop received {r['received']} messages · sent {r['sent']} replies\n{r['result']}")
            else:
                counts.configure(text="Laptop received 0 messages · sent 0 replies")
            root.update()
            await asyncio.sleep(.08)
        root.destroy()


def run_job(host, job):
    token = bytes.fromhex(job["id"])
    case = job["case"]
    sent = replies = 0
    if case in ("udp", "baseline"):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect((host, UDP))
            sock.settimeout(.4)
            for i in range(60):
                packet = (b"EIDdemo"+token+bytes([i])).ljust(12 if case == "udp" else 512, b".")
                try:
                    sock.send(packet)
                    sent += 1
                    replies += sock.recv(1024) == packet
                except OSError:
                    pass
                time.sleep(.02)
    elif case in ("ports", "tcp"):
        # Only connect to this simulator's five listening services.
        for port in SERVICES if case == "ports" else [SERVICES.start]:
            try:
                with socket.create_connection((host, port), timeout=.8) as sock:
                    sock.sendall(token)
                    with sock.makefile("rb") as stream:
                        for i in range(1 if case == "ports" else 40):
                            packet = bytes([i])*32
                            sock.sendall(packet)
                            sent += 1
                            if stream.read(32) != packet:
                                break
                            replies += 1
                            time.sleep(.02)
            except OSError:
                continue
    return sent, replies


def phone(host):
    pin = input("Pairing code on laptop: ").strip()
    msg = dict(pin=pin, client=secrets.token_hex(8))
    print("Waiting for a test. Keep this open.", flush=True)
    while True:
        try:
            with socket.create_connection((host, CONTROL), timeout=2) as sock:
                sock.sendall(json.dumps(msg).encode()+b"\n")
                with sock.makefile("rb") as stream:
                    reply = json.loads(stream.readline(2048))
            if "error" in reply:
                raise SystemExit(reply["error"])
            job = reply["job"]
            if job and job["id"] != msg.get("finished"):
                print(CASES[job["case"]], flush=True)
                sent, replies = run_job(host, job)
                msg.update(finished=job["id"], sent=sent, replies=replies)
                print(f"Phone sent {sent}, received {replies} replies", flush=True)
        except (OSError, ValueError):
            # Retain the final counts and submit them when a temporary block expires.
            pass
        time.sleep(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mode", choices=("laptop", "phone"))
    parser.add_argument("laptop_ip", type=ipaddress.IPv4Address)
    args = parser.parse_args()
    try:
        if args.mode == "laptop":
            asyncio.run(laptop(str(args.laptop_ip)))
        else:
            phone(str(args.laptop_ip))
    except KeyboardInterrupt:
        pass
    except OSError as exc:
        raise SystemExit(f"Could not open simulator listener: {exc}. Stop any earlier demo sender and check the laptop IP.")
