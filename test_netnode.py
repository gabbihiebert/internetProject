"""
Tests for the netnode.py fixes: the --drop-once list and on-time delayed sends.

To run them: python test_netnode.py
(They open real UDP sockets on 127.0.0.1, so close any running routers/hosts first.)
"""

import time
import unittest

import config as C
import packet as P
from netnode import NetNode


def make_cfg(delay_ms=0):
    # a tiny 2-device network on unusual ports so it never clashes with the real one
    return C.Config({
        "devices": [
            {"name": "X", "type": "host", "virtual_addr": "10.9.0.1", "udp_port": 6101},
            {"name": "Y", "type": "router", "virtual_addr": "10.9.0.2", "udp_port": 6102},
        ],
        "links": [{"a": "X", "b": "Y", "delay_ms": delay_ms}],
    })


class TestNetNode(unittest.TestCase):

    def tearDown(self):
        for n in getattr(self, "nodes", []):
            n.sock.close()

    def test_drop_once_list_is_read(self):
        # my specs end up in the drop list, ready to use
        cfg = make_cfg()
        x = NetNode(cfg, "X", drop_once=["RDATA:3", "PROBE:*"])
        self.nodes = [x]
        self.assertEqual(x.drop_once, {("RDATA", "3"), ("PROBE", "*")})

    def test_bad_drop_once_spec(self):
        # a spec without "TYPE:ID" is refused with a clear error
        with self.assertRaises(ValueError):
            NetNode(make_cfg(), "X", drop_once=["RDATA"])

    def test_forced_drop_happens_once(self):
        # the first RDATA 3 is lost, the second one gets through
        cfg = make_cfg()
        x, y = NetNode(cfg, "X", drop_once=["RDATA:3"]), NetNode(cfg, "Y")
        self.nodes = [x, y]
        pkt = P.Packet("10.9.0.1", "10.9.0.2", 16, "RDATA", 3, b"hi")
        x.send_packet("Y", pkt)
        self.assertIsNone(y.recv_packet(0.2))
        x.send_packet("Y", pkt)
        got = y.recv_packet(0.5)
        self.assertIsNotNone(got)
        self.assertEqual(got[1].msg_id, 3)

    def test_delayed_packet_is_on_time(self):
        # a 50 ms delayed packet arrives close to 50 ms later, not up to 100 ms late
        cfg = make_cfg(delay_ms=50)
        x, y = NetNode(cfg, "X"), NetNode(cfg, "Y")
        self.nodes = [x, y]
        start = time.monotonic()
        x.send_packet("Y", P.Packet("10.9.0.1", "10.9.0.2", 16, "PROBE", 1, b"hi"))
        x.recv_packet(timeout=1.0) # X waits; it must wake up in time to send the delayed packet
        got = y.recv_packet(0.5)
        took = time.monotonic() - start
        self.assertIsNotNone(got)
        self.assertLess(took, 0.09)


if __name__ == "__main__":
    unittest.main()