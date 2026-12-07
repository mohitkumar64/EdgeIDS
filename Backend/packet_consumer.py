import logging
import time
from types import SimpleNamespace

from live_model import BinaryModel, Extractor
from websocket_manager import manager
from rules_detector import RulesEngine

rules_engine = RulesEngine()


def consumer(que):
    extractor = Extractor()
    model = None

    while True:

        try:

            packet = que.get()

            # -------------------------
            # RULE DETECTOR STAGE (Runs directly on packet arrival)
            # -------------------------
            triggered_threats = rules_engine.check_packet(packet)
            for threat in triggered_threats:
                alert_event = {
                    "timestamp": time.time(),
                    "src": packet["src_ip"],
                    "dst": packet["dst_ip"],
                    "proto": packet["protocol"],
                    "prob": 0.0,  # Maintain pure ML score separated from rule alerts
                    "latency": 0.0,
                    "rule_triggered": True,
                    "threat_type": threat
                }
                print("🚨 RULE TRIGGERED:", alert_event)
                manager.broadcast_sync(alert_event)

            if any(packet.get(field) is None for field in ("ip_length", "ttl", "header", "client_mac", "direction")):
                continue
            proto = {"TCP": 6, "UDP": 17, "ICMP": 1}.get(packet["protocol"].upper())
            if proto is None:
                continue
            flags = sum(bit for name, bit in (("fin",1),("syn",2),("rst",4),("psh",8),("ack",16),("urg",32))
                        if packet.get(name + "_count", 0))
            sample = SimpleNamespace(mac=packet["client_mac"], src=packet["src_ip"], dst=packet["dst_ip"],
                sport=packet["src_port"], dport=packet["dst_port"], direction=packet["direction"], proto=proto,
                us=round(packet["timestamp"]*1e6), header=packet["header"], size=packet["ip_length"],
                flags=flags, ttl=packet["ttl"])
            _, raw = extractor.add(sample)
            if raw is not None:
                if model is None:
                    model = BinaryModel()
                started = time.perf_counter()
                score = model.score(raw)
                manager.broadcast_sync(dict(timestamp=packet["timestamp"], src=sample.src, dst=sample.dst,
                    proto=packet["protocol"], prob=score, latency=(time.perf_counter()-started)*1000))
        except Exception:
            logging.exception("Packet consumer failed")
