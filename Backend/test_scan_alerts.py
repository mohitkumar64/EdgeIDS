import unittest
from types import SimpleNamespace

from scan_alerts import ScanAlerts


class ScanTest(unittest.TestCase):
    def setUp(self):
        self.scans = ScanAlerts()

    def packet(self, host, port, reply=0, at=100, local_port=40000):
        local = "192.168.4.10"
        p = SimpleNamespace(mac="phone", proto=6, direction="in" if reply else "out",
                            src=host if reply else local, dst=local if reply else host,
                            sport=port if reply else local_port, dport=local_port if reply else port,
                            flags=reply or 2)
        self.scans.observe(p, at)

    def test_phone_browsing(self):
        for i in range(14):
            port = 80 if i == 0 else 443
            self.packet(i, port)
            self.packet(i, port, reply=0x12, at=101)
            self.packet(i, port, reply=0x14, at=101.2)
        self.scans.review(103)
        self.assertFalse(self.scans.alerts)

    def test_horizontal_requires_majority_and_wait(self):
        for i in range(10):
            self.packet(i, 443)
            if i < 4:
                self.packet(i, 443, reply=0x12, at=100.5)
            elif i < 9:
                self.packet(i, 443, reply=0x14, at=100.5)
        self.scans.review(101)
        self.assertFalse(self.scans.alerts)
        self.scans.review(103)
        self.assertIn("5 refused, 1 without a reply", self.scans.alerts[0]["detail"])
        self.scans.review(104)
        self.assertEqual(len(self.scans.alerts), 1)

    def test_original_false_positive_and_expiry(self):
        for i in range(10):
            self.packet(i, 443 if i else 80)
        self.scans.review(103)
        self.assertFalse(self.scans.alerts)
        self.packet(11, 443, at=112)
        self.scans.review(115)
        self.assertFalse(self.scans.alerts)

    def test_vertical_and_mixed(self):
        for port in range(5):
            self.packet(1, port)
        self.assertEqual([a["name"] for a in self.scans.alerts], ["Vertical port scan"])
        for port in range(3):
            self.packet(2, port)
        self.assertEqual(self.scans.alerts[0]["name"], "Mixed host/port sweep")
