"""Detect outbound scan patterns across connections using gateway capture time."""
from collections import OrderedDict, deque


class ScanAlerts:
    def __init__(self):
        self.clients = OrderedDict()
        self.alerts = deque(maxlen=80)

    def observe(self, packet, captured_at):
        if packet.direction != "out" or packet.proto != 6 or packet.flags & 0x12 != 0x02:
            return
        mac = packet.mac.upper()
        endpoints, cooldown = self.clients.pop(mac, ({}, {}))
        self.clients[mac] = endpoints, cooldown
        if len(self.clients) > 128:
            self.clients.popitem(last=False)

        now = packet.us
        for endpoint, seen in list(endpoints.items()):
            if now - seen > 10_000_000 or now < seen:
                del endpoints[endpoint]
        remote = str(packet.dst)
        endpoints.pop((remote, packet.dport), None)
        endpoints[remote, packet.dport] = now
        if len(endpoints) > 128:
            del endpoints[next(iter(endpoints))]

        hosts = {ip for ip, port in endpoints}
        ports = {port for ip, port in endpoints}
        host_ports = sum(ip == remote for ip, port in endpoints)
        patterns = (
            ("Vertical port scan", host_ports >= 5, f"{host_ports} ports on {remote}"),
            ("Horizontal scan", len(hosts) >= 10, f"{len(hosts)} destination IPs"),
            ("Mixed host/port sweep", len(hosts) > 1 and len(ports) > 1 and len(endpoints) >= 8,
             f"{len(endpoints)} IP/port pairs across {len(hosts)} hosts"),
        )
        matched = []
        for name, matches, detail in patterns:
            if matches and now >= cooldown.get(name, 0):
                self.alerts.appendleft(dict(at=captured_at, client_mac=mac, source_ip=str(packet.src),
                                            name=name, detail=detail))
                cooldown[name] = now + 30_000_000
                matched.append(name)
        return matched
