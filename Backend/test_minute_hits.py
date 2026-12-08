import time
import unittest
from unittest.mock import patch

import gateway as g


class MinuteHitsTest(unittest.TestCase):
    def setUp(self):
        g.reset_evidence()
        self.addCleanup(g.reset_evidence)

    def score(self, second, port=1, score=.99, mac="phone", remote="192.0.2.11"):
        g.record_score((mac, remote, port), score, int(second*1e6), time.time(), [])
        return g.decisions[0]

    def test_spaced_hits_across_connections(self):
        with patch.object(g, "policy", g.Policy(mode="automatic")), patch.object(g, "rule_state", return_value=None) as block:
            self.score(0)
            self.score(10, score=.1)
            self.score(25, port=2)
            self.score(30, mac="laptop")
            self.score(40, remote="192.0.2.12")
            block.assert_not_called()
            item = self.score(60, port=3)
            self.assertEqual((item["evidence"], item["minute_hits"], item["trigger"]),
                             (1, 3, "3 high scores in 60 seconds"))
            block.assert_called_once_with("AUTO", ("phone","192.0.2.11"), 90)

    def test_expiry_and_observation(self):
        with patch.object(g, "policy", g.Policy()), patch.object(g, "rule_state") as block:
            self.score(0)
            self.score(30)
            self.assertEqual(self.score(61)["minute_hits"], 2)
            self.assertIn("trigger", self.score(75))
            block.assert_not_called()
