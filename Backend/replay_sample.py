"""Replay the prepared dataset over local HTTP using the gateway's model."""
import json
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Thread

import numpy as np

from live_model import BinaryModel, FEATURE_NAMES

DATA = Path(__file__).resolve().parents[2] / "data"


def main():
    rows = np.load(DATA / "X_test_sample.npy", allow_pickle=False)
    labels = np.load(DATA / "y_test_sample.npy", allow_pickle=False).reshape(-1)
    width = len(FEATURE_NAMES)
    if (rows.shape not in ((len(labels), width), (len(labels), width, 1))
            or not len(labels) or not np.isin(labels, [0, 1]).all()):
        raise ValueError("Expected one binary label per 30-feature row")
    model = BinaryModel()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            row = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            score = model.scaled_score(row)
            body = json.dumps({"score": score}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    scores = []
    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever)
        thread.start()
        client = HTTPConnection(*server.server_address, timeout=10)
        try:
            for row in rows:
                client.request("POST", "/score", json.dumps(row.reshape(width).tolist()),
                               headers={"Content-Type": "application/json"})
                response = client.getresponse()
                if response.status != 200:
                    raise RuntimeError(f"Row {len(scores) + 1} returned HTTP {response.status}")
                scores.append(json.loads(response.read())["score"])
        finally:
            client.close()
            server.shutdown()
            thread.join()

    print(f"Scored {len(scores)} rows in {len(scores)} separate HTTP requests")
    for cutoff in (0.5, 0.95):
        predicted = np.asarray(scores) >= cutoff
        missed = np.count_nonzero((labels == 1) & ~predicted)
        false_alarms = np.count_nonzero((labels == 0) & predicted)
        correct = len(labels) - missed - false_alarms
        print(f"Cutoff {cutoff:.2f} | accuracy {correct/len(labels):.1%} | "
              f"missed attacks {missed}/{sum(labels == 1)} | "
              f"false alarms {false_alarms}/{sum(labels == 0)}")


if __name__ == "__main__":
    main()
