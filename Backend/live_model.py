"""Gateway model inputs. Live packet grouping is provisional until PCAP parity testing."""
from collections import OrderedDict
from math import sqrt
from pathlib import Path
from statistics import fmean
from threading import Lock
import json

MODEL_DIR = Path(__file__).with_name("model")
SCALER = json.loads((MODEL_DIR / "scaler_binary.json").read_text())
FEATURE_NAMES = tuple(SCALER["names"])
WINDOW = 10


class Moments:
    def __init__(self):
        self.n = self.total = self.mean = self.m2 = 0
        self.low = float("inf")
        self.high = 0

    def add(self, x):
        self.n += 1
        self.total += x
        delta = x - self.mean
        self.mean += delta / self.n
        self.m2 += delta * (x - self.mean)
        self.low = min(self.low, x)
        self.high = max(self.high, x)

    @property
    def variance(self):
        return self.m2 / self.n if self.n else 0


class Flow:
    def __init__(self, us):
        self.first = self.last = us
        self.sizes = Moments()
        self.directions = {"in": Moments(), "out": Moments()}
        self.headers = 0
        self.counts = dict.fromkeys(("rst_count", "urg_count", "syn_count", "fin_count"), 0)
        self.rows = []
        self.window_rules = set()
        self.lengths = {"in": [], "out": []}

    def append(self, p):
        size = p.size + 14  # IPv4 total length plus the observed Ethernet header.
        all_sizes = self.sizes
        all_sizes.add(size)
        self.directions[p.direction].add(size)
        self.lengths[p.direction].append(size)
        inbound, outbound = self.directions.values()
        seconds = (p.us - self.first) / 1e6
        self.headers += p.header
        for name, mask in (("rst_count", 4), ("urg_count", 32), ("syn_count", 2), ("fin_count", 1)):
            self.counts[name] += bool(p.flags & mask)
        # Pair by arrival order within each direction in this emission window.
        pairs = list(zip(self.lengths["in"], self.lengths["out"]))
        covariance = 0.0
        if len(pairs) > 1:
            x, y = zip(*pairs)
            covariance = fmean(a*b for a,b in pairs) - fmean(x)*fmean(y)
        row = dict(self.counts, Radius=sqrt(inbound.variance + outbound.variance),
                   Magnitue=sqrt(inbound.mean + outbound.mean),
                   Variance=inbound.variance/outbound.variance if outbound.variance else 0,
                   Std=sqrt(all_sizes.variance), AVG=all_sizes.mean, flow_duration=seconds,
                   Max=all_sizes.high, Header_Length=self.headers, IAT=p.us-self.last,
                   Covariance=covariance, ack_flag_number=int(bool(p.flags & 16)), Duration=p.ttl,
                   Number=all_sizes.n, Weight=inbound.n*outbound.n, Min=all_sizes.low,
                   Srate=outbound.n/seconds if seconds else 0, Rate=all_sizes.n/seconds if seconds else 0,
                   syn_flag_number=int(bool(p.flags & 2)), HTTPS=int(p.proto==6 and 443 in (p.sport,p.dport)),
                   TCP=int(p.proto==6), UDP=int(p.proto==17), ICMP=int(p.proto==1),
                   HTTP=int(p.proto==6 and 80 in (p.sport,p.dport)))
        row.update({"Tot size": size, "Tot sum": all_sizes.total, "Protocol Type": p.proto})
        self.last = p.us
        self.rows.append([row[k] for k in FEATURE_NAMES])
        if len(self.rows) == WINDOW:
            result = [fmean(column) for column in zip(*self.rows)]
            self.rows.clear()
            self.lengths = {"in": [], "out": []}
            return result
        return None


class Extractor:
    def __init__(self):
        self.flows = OrderedDict()

    @staticmethod
    def key(p):
        local, remote, lp, rp = (p.src,p.dst,p.sport,p.dport) if p.direction == "out" else (p.dst,p.src,p.dport,p.sport)
        return (p.mac.upper(), str(remote), str(local), lp, rp, p.proto)

    def add(self, p):
        key = self.key(p)
        flow = self.flows.pop(key, None)
        if not flow or p.us < flow.last or p.us-flow.last > 5_000_000:
            flow = Flow(p.us)
        self.flows[key] = flow
        if len(self.flows) > 256:
            self.flows.popitem(last=False)
        return key, flow.append(p)


class BinaryModel:
    def __init__(self):
        import numpy as np
        import tensorflow as tf
        self.np = np
        self.scale = np.array(SCALER["scale"])
        self.offset = np.array(SCALER["offset"])
        self.lock = Lock()
        self.engine = tf.lite.Interpreter(model_path=str(MODEL_DIR / "model_quantized.tflite"), num_threads=1)
        self.engine.allocate_tensors()
        self.input = self.engine.get_input_details()[0]["index"]
        self.output = self.engine.get_output_details()[0]["index"]
        for row, expected in SCALER["self_test"]:
            if abs(self.scaled_score(row) - expected) > 0.015:
                raise ValueError("Model reference prediction failed")

    def scaled_score(self, scaled):
        with self.lock:
            tensor = self.np.asarray(scaled, dtype=self.np.float32).reshape(1, 30, 1)
            self.engine.set_tensor(self.input, tensor)
            self.engine.invoke()
            return float(self.engine.get_tensor(self.output).item())

    def score(self, raw):
        return self.scaled_score(self.np.asarray(raw)*self.scale + self.offset)
