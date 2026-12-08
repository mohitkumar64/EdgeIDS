"""Exercise the real model, rule database and gateway protocol using only loopback."""
import asyncio
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from websockets.asyncio.client import connect

BASE = Path(__file__).resolve().parent
MAC = "02:00:00:00:00:01"
REMOTE = "198.51.100.1"


class GatewayTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            self.port = sock.getsockname()[1]
        env = dict(os.environ, EDGEIDS_RULE_DB=str(Path(self.temp.name)/"rules.db"),
                   EDGEIDS_ADMIN_TOKEN="test-admin", EDGEIDS_GATEWAY_TOKEN="test-gateway", TF_CPP_MIN_LOG_LEVEL="3")
        self.server = subprocess.Popen([sys.executable, "-m", "uvicorn", "gateway:app", "--host",
                                        "127.0.0.1", "--port", str(self.port)], cwd=BASE, env=env,
                                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(self.stop_server)
        self.base = f"127.0.0.1:{self.port}/gateways/edgeids-01"
        self.seq = 0
        for _ in range(200):
            try:
                status = await self.api("status")
            except OSError:
                await asyncio.sleep(.05)
                continue
            if status["model_state"] == "Ready":
                break
            await asyncio.sleep(.05)
        else:
            self.fail("Backend/model failed to become ready")

    def stop_server(self):
        self.server.terminate()
        self.server.wait(timeout=10)

    async def api(self, path, body=None):
        def call():
            request = Request(f"http://{self.base}/{path}",
                              data=json.dumps(body).encode() if body is not None else None,
                              headers={"Authorization":"Bearer test-admin","Content-Type":"application/json"})
            with urlopen(request, timeout=3) as response:
                return json.load(response)
        return await asyncio.to_thread(call)

    async def batch(self, ws, count=10, skip=0, remote=REMOTE):
        self.seq += skip
        samples = []
        for _ in range(count):
            self.seq += 1
            samples.append(dict(seq=self.seq, us=self.seq*1000, mac=MAC, direction="out",
                                src="192.168.4.10", dst=remote, sport=40000, dport=443, proto=6,
                                ttl=64, size=40, header=20, flags=2, dropped=False))
        await ws.send(json.dumps(dict(type="TELEMETRY",samples=samples,lost=0,now_us=self.seq*1000)))

    async def snapshot(self, ws):
        snap = json.loads(await asyncio.wait_for(ws.recv(), 4))
        self.assertEqual(snap["type"], "SYNC_RULES")
        await ws.send(json.dumps(dict(type="RULES_APPLIED", version=snap["version"])))
        return snap

    async def test_dashboard_and_prevention(self):
        headers = {"Authorization":"Bearer test-gateway"}
        async with connect(f"ws://{self.base}/ws", additional_headers=headers, proxy=None) as ws:
            await ws.send(json.dumps(dict(type="HELLO",boot="test",protected=["192.168.4.1"])))
            await self.snapshot(ws)
            await ws.send(json.dumps(dict(type="REPORT",drops=7,clients=[dict(mac=MAC,ip="192.168.4.10")],rules=[])))
            for _ in range(3):
                await self.batch(ws)
            await asyncio.sleep(.15)
            st = await self.api("status")
            self.assertEqual(st["policy"]["mode"], "observe")
            self.assertEqual(len(st["scores"]), 3)
            self.assertEqual(st["rules"], [])
            self.assertEqual(st["report"]["drops"], 7)
            self.assertEqual(st["activity"][0]["packets"], 30)
            self.assertEqual(st["scores"][0]["minute_hits"], 3)
            await self.api("clear-stats", {})
            await self.batch(ws)
            for _ in range(40):
                after = await self.api("status")
                if len(after["scores"]) > len(st["scores"]):
                    break
                await asyncio.sleep(.05)
            self.assertEqual(after["scores"][0]["minute_hits"], 1)
            self.assertEqual(after["scores"][0]["evidence"], 1)
            manual = dict(client_mac=MAC, remote_ip="203.0.113.8")
            await self.api("block", dict(manual, seconds=10))
            self.assertEqual((await self.snapshot(ws))["rules"][0]["source"], "manual")
            await self.api("unblock", manual)
            self.assertEqual((await self.snapshot(ws))["rules"], [])
            settings = dict(mode="automatic", threshold=.95, windows=2, seconds=2)
            with self.assertRaises(HTTPError):
                await self.api("policy", settings)
            await self.api("policy", dict(settings, live_validation_confirmed=True))
            await self.batch(ws)
            await self.batch(ws, skip=1)
            await asyncio.sleep(.1)
            self.assertEqual((await self.api("status"))["rules"], [])
            await self.batch(ws)
            rule = (await self.snapshot(ws))["rules"][0]
            self.assertEqual((rule["source"],rule["client_mac"],rule["remote_ip"]), ("model",MAC,REMOTE))
            self.assertLessEqual(rule["remaining_ms"],2000)
            await asyncio.sleep(.05)
            scores = (await self.api("status"))["scores"]
            self.assertTrue(any(s["action"]=="Block acknowledged" and s["latency_ms"]>=0 for s in scores))
            self.assertEqual((await self.snapshot(ws))["rules"], [])
            await self.batch(ws,remote="192.168.4.1")
            await self.batch(ws,remote="192.168.4.1")
            await asyncio.sleep(.1)
            self.assertEqual((await self.api("status"))["rules"], [])


if __name__ == "__main__":
    unittest.main()
