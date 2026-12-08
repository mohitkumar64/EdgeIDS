"""Alert-only TCP scan detection for one gateway."""
from collections import OrderedDict, defaultdict, deque
from dataclasses import dataclass, field
import time

WINDOW = 10.0
REPLY_WAIT = 2.0
COOLDOWN = 30.0


@dataclass
class Attempt:
    start: float
    outcome: str = "pending"


@dataclass
class Client:
    source: str
    attempts: dict = field(default_factory=dict)
    cooldown: dict = field(default_factory=dict)

    def prune(self, now):
        for key in [k for k, a in self.attempts.items() if now - a.start > WINDOW]:
            del self.attempts[key]


class ScanAlerts:
    def __init__(self):
        self.clients = OrderedDict()
        self.alerts = deque(maxlen=80)

    def emit(self, mac, client, now, name, detail):
        if now < client.cooldown.get(name, 0):
            return False
        self.alerts.appendleft(dict(at=now, client_mac=mac, source_ip=client.source,
                                    name=name, detail=detail))
        client.cooldown[name] = now + COOLDOWN
        return True

    def observe(self, packet, captured_at):
        if packet.proto != 6:
            return
        mac = packet.mac.upper()
        if packet.direction == "in":
            client = self.clients.get(mac)
            if not client:
                return
            key = (packet.src, packet.sport, packet.dst, packet.dport)
            attempt = client.attempts.get(key)
            if attempt and captured_at - attempt.start <= WINDOW:
                if packet.flags & 0x12 == 0x12:
                    attempt.outcome = "answered"
                elif packet.flags & 0x04 and attempt.outcome == "pending":
                    attempt.outcome = "refused"
            return
        if packet.flags & 0x12 != 0x02:
            return

        client = self.clients.pop(mac, None) or Client(str(packet.src))
        self.clients[mac] = client
        if len(self.clients) > 128:
            self.clients.popitem(last=False)
        client.prune(captured_at)
        key = (packet.dst, packet.dport, packet.src, packet.sport)
        if key in client.attempts:
            return  # A retransmission is still the same attempt.
        client.attempts[key] = Attempt(captured_at)
        if len(client.attempts) > 256:
            del client.attempts[next(iter(client.attempts))]

        ports_by_host = defaultdict(set)
        for host, port, _, _ in client.attempts:
            ports_by_host[host].add(port)
        host_ports = len(ports_by_host[packet.dst])
        matches = []
        if host_ports >= 5 and self.emit(mac, client, captured_at, "Vertical port scan",
                                          f"{host_ports} ports on {packet.dst}"):
            matches.append("Vertical port scan")
        multi = [ports for ports in ports_by_host.values() if len(ports) >= 3]
        pairs = sum(map(len, multi))
        if len(multi) >= 2 and pairs >= 8 and self.emit(mac, client, captured_at,
                "Mixed host/port sweep", f"{pairs} IP/port pairs across {len(multi)} hosts with 3+ ports each"):
            matches.append("Mixed host/port sweep")
        return matches

    def review(self, now=None):
        """Count unanswered attempts even when the client stops sending packets."""
        now = time.time() if now is None else now
        for mac, client in self.clients.items():
            client.prune(now)
            if len(client.attempts) < 10 or now < client.cooldown.get("Horizontal scan", 0):
                continue
            by_port = defaultdict(dict)
            for (host, port, _, _), attempt in client.attempts.items():
                outcome = attempt.outcome
                if outcome == "pending" and now - attempt.start >= REPLY_WAIT:
                    outcome = "unanswered"
                # One host gets one vote. A success or a still-pending retry
                # takes precedence over a previous failure for that host.
                hosts = by_port[port]
                previous = hosts.get(host)
                if previous != "answered" and (previous != "pending" or outcome == "answered"):
                    hosts[host] = outcome
            for port, hosts in by_port.items():
                if len(hosts) < 10:
                    continue
                refused = sum(value == "refused" for value in hosts.values())
                unanswered = sum(value == "unanswered" for value in hosts.values())
                if 2 * (refused + unanswered) > len(hosts):
                    self.emit(mac, client, now, "Horizontal scan",
                              f"{len(hosts)} hosts on port {port}; {refused} refused, {unanswered} without a reply")
                    break
