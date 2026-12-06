import unittest
from types import SimpleNamespace
from correlation import RequestTable


class TestCorrelation(unittest.TestCase):
    def setUp(self):
        self.t = RequestTable()
        self.t.register(7, "10.0.0.2", "ECHO", timeout=1.0)

    def test_accept_matching(self):
        req = self.t.accept(SimpleNamespace(msg_id=7, msg_type="ECHO", src="10.0.0.2"))
        self.assertIsNotNone(req)
        self.assertTrue(req.done)
        self.assertIsNotNone(req.rtt_ms)

    def test_reject_wrong_src(self):
        self.assertIsNone(self.t.accept(SimpleNamespace(msg_id=7, msg_type="ECHO", src="10.0.0.9")))

    def test_reject_wrong_type(self):
        self.assertIsNone(self.t.accept(SimpleNamespace(msg_id=7, msg_type="RDATA", src="10.0.0.2")))

    def test_reject_duplicate_reply(self):
        pkt = SimpleNamespace(msg_id=7, msg_type="ECHO", src="10.0.0.2")
        self.assertIsNotNone(self.t.accept(pkt))
        self.assertIsNone(self.t.accept(pkt))

    def test_expiry(self):
        self.t.register(8, "10.0.0.2", "ECHO", timeout=-1.0)
        self.assertEqual([r.msg_id for r in self.t.expired()], [8])
        
    def test_reject_late_reply(self):
        # an echo that comes back after the timeout is late, so it is not a success
        self.t.register(9, "10.0.0.2", "ECHO", timeout=-1.0)
        self.assertIsNone(self.t.accept(SimpleNamespace(msg_id=9, msg_type="ECHO", src="10.0.0.2")))

if __name__ == "__main__":
    unittest.main()