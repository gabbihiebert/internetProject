# netnode.py - UDP socket wrapper, neighbor enforcement, loss/delay injection,
# and the Network adapter that lets reliable.py plug into real UDP sockets.

import heapq
import logging
import os
import random
import socket
import time

import packet as P
from config import load as load_config
from logfields import fmt


MAX_WIRE = 1200


class NetNode:
    # Base UDP node shared by Host and Router; enforces neighbor-only sends.

    def __init__(self, cfg, name: str, run_id: str = None, seed: int = None, drop_once=None):
        # Bind a UDP socket, remember config, prepare delay heap and logger.
        
        self.cfg = cfg
        self.name = name
        self.run_id = run_id or time.strftime("%Y%m%d-%H%M%S")
        self._rng = random.Random(seed)
        self._seed = seed

        # my forced drops for tests. "TYPE:ID" (like RDATA:3) drops that packet ONE time.
        # "TYPE:*" (like PROBE:*) drops the first packet of that type, whatever its id.
        self.drop_once = set()
        for spec in (drop_once or []):
            kind, sep, num = spec.partition(":")
            if not sep or not kind or not num:
                raise ValueError(f"bad --drop-once spec '{spec}' (want TYPE:ID or TYPE:*)")
            self.drop_once.add((kind, num))

        d = cfg.device(name)
        self.vaddr = d["virtual_addr"]
        self.kind = d["type"]

        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(cfg.endpoint(name))
        self.sock.settimeout(0.1)

        self._delayed = []
        self._seq = 0

        self.log = logging.getLogger(name)
        self.log.setLevel(logging.INFO)

        if not self.log.handlers:
            fmt = logging.Formatter(
                f"%(asctime)s run={self.run_id} dev={name} %(levelname)s %(message)s")
            sh = logging.StreamHandler()
            sh.setFormatter(fmt)
            self.log.addHandler(sh)

        self.log.info(f"started kind={self.kind} vaddr={self.vaddr} "
                      f"endpoint={cfg.endpoint(name)} seed={seed}")

    def send_packet(self, neighbor: str, pkt, msg_id=None) -> bool:
        # Serialize and send a Packet to a configured neighbor with delay/loss applied.
        if neighbor not in self.cfg.neighbors(self.name):
            self.log.error(f"REFUSE send to non-neighbor '{neighbor}'")
            return False

        raw = P.encode(pkt)

        if len(raw) > MAX_WIRE:
            self.log.error(f"REFUSE oversized send len={len(raw)} > {MAX_WIRE}")
            return False

        # forced drop (for my tests): if this packet is on my drop list, lose it one time
        forced = None
        if (pkt.msg_type, str(pkt.msg_id)) in self.drop_once:
            forced = (pkt.msg_type, str(pkt.msg_id))
        elif (pkt.msg_type, "*") in self.drop_once:
            forced = (pkt.msg_type, "*")

        if forced:
            self.drop_once.remove(forced)
            self.log.info(fmt("DROP", msg_id=pkt.msg_id, msg_type=pkt.msg_type, src=pkt.src, dst=pkt.dst, next_hop=neighbor, hop=pkt.hop_limit, link=f"{self.name}->{neighbor}", extra="reason=drop_once"))
            return True

        cond = self.cfg.link_condition(self.name, neighbor)

        # random loss on this link (my seed makes it repeatable)
        if cond["loss"] > 0 and self._rng.random() < cond["loss"]:
            self.log.info(fmt("DROP", msg_id=pkt.msg_id, msg_type=pkt.msg_type, src=pkt.src, dst=pkt.dst, next_hop=neighbor, hop=pkt.hop_limit, link=f"{self.name}->{neighbor}", extra=f"reason=injected_loss loss={cond['loss']} seed={self._seed}"))
            return True

        if cond["delay_ms"] > 0:
            # added delay: I put the packet in a waiting line and send it when its time comes
            deliver_at = time.monotonic() + cond["delay_ms"] / 1000.0
            self._seq += 1
            heapq.heappush(self._delayed, (deliver_at, self._seq, neighbor, raw, pkt))
            self.log.info(fmt("SEND_DELAYED", msg_id=pkt.msg_id, msg_type=pkt.msg_type, src=pkt.src, dst=pkt.dst, next_hop=neighbor, hop=pkt.hop_limit, link=f"{self.name}->{neighbor}", extra=f"delayed_ms={cond['delay_ms']}"))

        else:
            self.sock.sendto(raw, self.cfg.endpoint(neighbor))
            self.log.info(fmt("SEND", msg_id=pkt.msg_id, msg_type=pkt.msg_type, src=pkt.src, dst=pkt.dst, next_hop=neighbor, hop=pkt.hop_limit, extra=f"len={len(raw)}"))

        return True

    def _drain_delayed(self):
        # Send any delayed packets whose delivery time has passed.
        now = time.monotonic()

        while self._delayed and self._delayed[0][0] <= now:
            _, _, neighbor, raw, pkt = heapq.heappop(self._delayed)

            try:
                self.sock.sendto(raw, self.cfg.endpoint(neighbor))
                self.log.info(fmt("SEND_FLUSH", msg_id=pkt.msg_id, msg_type=pkt.msg_type, src=pkt.src, dst=pkt.dst, next_hop=neighbor, hop=pkt.hop_limit, extra=f"len={len(raw)}"))

            except OSError as e:
                self.log.error(f"flush send to {neighbor} failed: {e}")
    
    def flush_all(self):
        # before I quit, I wait until every delayed packet has really been sent
        while self._delayed:
            self._drain_delayed()
            time.sleep(0.005)

    def recv_packet(self, timeout: float = 0.1):
        # Poll for one valid packet from a configured neighbor; return (src_name, Packet) or None.
        self._drain_delayed()

        # I never sleep past the time my next delayed packet is due,
        # so delayed packets go out on time (not up to 0.1 s late)
        if self._delayed:
            time_left = self._delayed[0][0] - time.monotonic()
            timeout = max(0.001, min(timeout, time_left))

        self.sock.settimeout(timeout)

        try:
            raw, addr = self.sock.recvfrom(MAX_WIRE + 100)

        except socket.timeout:
            self._drain_delayed() # my wait may have ended because a delayed packet is due
            return None

        except OSError as e:
            self.log.error(f"recv error: {e}")
            return None

        src_name = self.cfg.name_for_port(addr[1])

        if src_name is None or src_name not in self.cfg.neighbors(self.name):
            self.log.warning(fmt("DROP", extra=f"reason=non_neighbor endpoint={addr[0]}:{addr[1]}"))
            return None

        pkt = P.decode(raw)

        if pkt is None:
            self.log.warning(fmt("DROP", next_hop="-", extra=f"reason=malformed_packet from={src_name} len={len(raw)}"))
            return None

        return src_name, pkt


class NetworkAdapter:
    # Adapter exposing send(dest, msg_type, msg_id, payload) / recv(timeout) for reliable.py.

    def __init__(self, node: NetNode, dst_vaddr: str = None):
        # Wrap a NetNode so Gabbi's reliable code can call .send and .recv.
        self.node = node
        self.dst_vaddr = dst_vaddr
        self._inbox = []

    def _first_hop(self, dst_vaddr: str):
        # Look up the neighbor name to reach a destination virtual address.
        tbl = self.node.cfg.forwarding_table(self.node.name)

        return tbl.get(dst_vaddr)

    def send(self, dest_vaddr: str, msg_type: str, msg_id: int, payload: bytes):
        # Build a Packet and ship it toward dest_vaddr through the first-hop neighbor.
        pkt = P.Packet(self.node.vaddr, dest_vaddr, 16, msg_type, msg_id, payload)
        nh = self._first_hop(dest_vaddr)

        if nh is None:
            self.node.log.warning(fmt("DROP", msg_id=msg_id, msg_type=msg_type, src=self.node.vaddr, dst=dest_vaddr, extra="reason=no_route"))
            return

        self.node.send_packet(nh, pkt, msg_id=msg_id)

    def recv(self, timeout: float):
        # Return the next inbound Packet addressed to us, or None after timeout.
        deadline = time.monotonic() + timeout

        while True:
            if self._inbox:
                return self._inbox.pop(0)

            remaining = deadline - time.monotonic()

            if remaining <= 0:
                return None

            got = self.node.recv_packet(min(remaining, 0.05))

            if got is None:
                continue

            src_name, pkt = got

            if pkt.dst != self.node.vaddr:
                self.node.log.warning(fmt("DROP", msg_id=pkt.msg_id, msg_type=pkt.msg_type, src=pkt.src, dst=pkt.dst, hop=pkt.hop_limit, extra="reason=wrong_dest"))
                continue

            self._inbox.append(pkt)


def open_node(config_path: str, name: str, run_id: str = None,
              seed: int = None, drop_once=None, port=None) -> NetNode:
    cfg = load_config(config_path)
    # if my test scripts set RUN_ID, all 6 processes share one run id in their logs
    run_id = run_id or os.environ.get("RUN_ID")
    if port is not None:
        cfg._devices[name]["udp_port"] = port
    return NetNode(cfg, name, run_id=run_id, seed=seed, drop_once=drop_once)