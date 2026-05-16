import random
import time
import requests

URL = "http://127.0.0.1:7000/post"

# -----------------------------------
# SIMULATED DEVICES
# -----------------------------------

devices = [
    "192.168.0.10",
    "192.168.0.11",
    "192.168.0.12",
    "192.168.0.13",
    "192.168.0.14",
]

servers = [
    "8.8.8.8",
    "1.1.1.1",
    "192.168.0.1",
]

protocols = ["TCP", "UDP"]

# -----------------------------------
# ACTIVE FLOWS
# -----------------------------------

flows = []

for _ in range(10):

    flow = {
        "src_ip": random.choice(devices),
        "dst_ip": random.choice(servers),
        "protocol": random.choice(protocols),

        "src_port": random.randint(1000, 65000),
        "dst_port": random.choice([80, 443, 53, 1883]),

        "attack": random.random() < 0.15
    }

    flows.append(flow)

print("Traffic generator started...")

# -----------------------------------
# MAIN LOOP
# -----------------------------------

while True:

    flow = random.choice(flows)

    attack_mode = flow["attack"]

    # -----------------------------------
    # NORMAL TRAFFIC
    # -----------------------------------

    if not attack_mode:

        packet = {

            "src_ip": flow["src_ip"],
            "dst_ip": flow["dst_ip"],

            "src_port": flow["src_port"],
            "dst_port": flow["dst_port"],

            "protocol": flow["protocol"],

            "bytes": random.randint(60, 1500),

            "packets": 1,

            "timestamp": time.time(),

            "syn_count": random.choice([0, 1]),
            "ack_count": random.randint(1, 3),

            "fin_count": random.choice([0, 1]),
            "rst_count": 0,
            "psh_count": random.choice([0, 1])
        }

        delay = random.uniform(0.05, 0.3)

    # -----------------------------------
    # ATTACK TRAFFIC
    # -----------------------------------

    else:

        packet = {

            "src_ip": flow["src_ip"],
            "dst_ip": flow["dst_ip"],

            "src_port": flow["src_port"],
            "dst_port": flow["dst_port"],

            "protocol": "TCP",

            "bytes": random.randint(40, 300),

            "packets": 1,

            "timestamp": time.time(),

            "syn_count": random.randint(5, 20),

            "ack_count": random.choice([0, 0, 1]),

            "fin_count": 0,

            "rst_count": random.choice([0, 1]),

            "psh_count": 0
        }

        delay = random.uniform(0.001, 0.03)

    # -----------------------------------
    # SEND TO BACKEND
    # -----------------------------------

    try:

        r = requests.post(
            URL,
            json=packet,
            timeout=2
        )

        print(
            f"{packet['src_ip']} "
            f"-> "
            f"{packet['dst_ip']} "
            f"| {packet['protocol']} "
            f"| attack={attack_mode} "
            f"| status={r.status_code}"
        )

    except Exception as e:

        print("SEND ERROR:", e)

    time.sleep(delay)