"""Run a local dashboard demo using generated metadata and a temporary rule database."""
import argparse
import asyncio
import json
import os
import tempfile
from pathlib import Path

import uvicorn
from websockets.asyncio.client import connect


async def run(check):
    with tempfile.TemporaryDirectory() as directory:
        os.environ.update(EDGEIDS_RULE_DB=str(Path(directory) / "rules.db"),
                          EDGEIDS_ADMIN_TOKEN="demo-admin", EDGEIDS_GATEWAY_TOKEN="demo-gateway")
        from gateway import app, status

        server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=7011, log_level="warning"))
        serving = asyncio.create_task(server.serve())
        try:
            while not server.started:
                if serving.done():
                    await serving
                    return
                await asyncio.sleep(.05)
            async with connect("ws://127.0.0.1:7011/gateways/edgeids-01/ws",
                               additional_headers={"Authorization": "Bearer demo-gateway"}, proxy=None) as ws:
                async def send(**fields):
                    await ws.send(json.dumps(fields))
                await send(type="HELLO", boot="scan-demo", protected=[])
                snapshot = json.loads(await ws.recv())
                await send(type="RULES_APPLIED", version=snapshot["version"])
                scenarios = [
                    (6, [(1, 443)] * 10),  # Repeated TCP SYN metadata.
                    (6, [(1, port) for port in range(8000, 8005)]),
                    (6, [(host, 443) for host in range(1, 11)]),
                    (6, [(host, port) for host in (1, 2) for port in range(8000, 8004)]),
                    (17, [(5, 443)] * 10),  # UDP burst metadata.
                    (1, [(6, 0)] * 10),     # ICMP burst metadata.
                ]
                seq = 0
                clients = []
                for index, (protocol, endpoints) in enumerate(scenarios, 1):
                    mac = f"02:00:00:00:00:{index:02X}"
                    local = f"192.168.4.{10 + index}"
                    clients.append(dict(mac=mac, ip=local))
                    samples = []
                    for host, port in endpoints:
                        seq += 1
                        samples.append(dict(seq=seq, us=seq*1000, mac=mac, direction="out", src=local,
                                            dst=f"198.51.100.{host}", sport=0 if protocol == 1 else 40000, dport=port, proto=protocol,
                                            ttl=64, size=40 if protocol == 6 else 256, header=20,
                                            flags=2 if protocol == 6 else 0, dropped=False))
                    await send(type="TELEMETRY", samples=samples, lost=0, now_us=seq*1000)
                await send(type="REPORT", clients=clients, drops=0, rules=[])
                for _ in range(300):
                    state = await status()
                    if len(state["scores"]) == 3 and len(state["scan_alerts"]) == 3:
                        break
                    await asyncio.sleep(.05)
                expected = {"Vertical port scan", "Horizontal scan", "Mixed host/port sweep"}
                if ({a["name"] for a in state["scan_alerts"]} != expected or
                        {row["proto"] for row in state["packet_feed"] if row["prob"] is not None
                         and row["prob"] >= state["policy"].threshold} != {"TCP", "UDP", "ICMP"} or
                        len(state["packet_feed"]) != seq or state["rules"]):
                    raise RuntimeError(f"Demo did not produce expected results. Model: {state['model_state']}")
                print("Verified three scan alerts and three model alerts (TCP SYN, UDP and ICMP examples). No blocks.", flush=True)
                if not check:
                    print("Demo backend ready on port 7011. Dashboard token: demo-admin", flush=True)
                    while not server.should_exit:
                        await send(type="REPORT", clients=clients, drops=0, rules=[])
                        await asyncio.sleep(3)
        finally:
            server.should_exit = True
            await serving


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Verify the results and exit")
    asyncio.run(run(parser.parse_args().check))
