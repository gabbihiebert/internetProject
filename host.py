# host.py - end host. Probe/echo (best-effort) OR reliable transfer via Gabbi's code.

import argparse
import time

import packet as P
from netnode import NetworkAdapter, open_node
from logfields import fmt
from correlation import RequestTable


MSG_PROBE = "PROBE"
MSG_ECHO  = "ECHO"


def echo_responder(node):
    # Return a handler that answers PROBE packets with ECHO carrying same msg_id/payload.
    def handle(src_name, pkt):
        if pkt.dst != node.vaddr:
            node.log.warning(fmt("DROP", msg_id=pkt.msg_id, msg_type=pkt.msg_type,
                                 src=pkt.src, dst=pkt.dst, next_hop="-",
                                 hop=pkt.hop_limit, extra="reason=wrong_dest"))
            return

        if pkt.msg_type == MSG_PROBE:
            reply = P.Packet(node.vaddr, pkt.src, 16, MSG_ECHO, pkt.msg_id, pkt.payload)
            nh = node.cfg.forwarding_table(node.name).get(pkt.src)
            if nh is None:
                node.log.warning(fmt("DROP", msg_id=pkt.msg_id, msg_type=MSG_ECHO,
                                     src=node.vaddr, dst=pkt.src, next_hop="-",
                                     hop=reply.hop_limit, extra="reason=no_return_route"))
                return
            node.send_packet(nh, reply, msg_id=pkt.msg_id)
    return handle


def run_probes(node, dst_vaddr: str, count: int, interval: float, timeout: float):
    # Send `count` probes, match each ECHO by msg_id/src/type, report finite timeouts.
    table = RequestTable()
    msg_id_base = int(time.time()) % 1_000_000_000
    nh = node.cfg.forwarding_table(node.name).get(dst_vaddr)
    if nh is None:
        node.log.warning(fmt("DROP", msg_type=MSG_PROBE, src=node.vaddr,
                             dst=dst_vaddr, extra="reason=no_route"))
        return

    for i in range(count):
        msg_id = msg_id_base + i
        req = table.register(msg_id, dst_vaddr, MSG_ECHO, timeout)
        pkt = P.Packet(node.vaddr, dst_vaddr, 16, MSG_PROBE, msg_id, f"probe-{i}".encode())
        node.send_packet(nh, pkt, msg_id=msg_id)

        while not req.done and not req.expired(time.monotonic()):
            got = node.recv_packet(timeout=min(0.05, max(0.0, req.deadline - time.monotonic())))
            if got is None:
                continue
            _, rpkt = got
            hit = table.accept(rpkt)
            if hit is not None:
                node.log.info(fmt("ECHO_MATCH", msg_id=hit.msg_id, msg_type=MSG_ECHO,
                                  src=rpkt.src, dst=rpkt.dst, next_hop="-",
                                  hop=rpkt.hop_limit,
                                  extra=f"rtt_ms={hit.rtt_ms:.1f}"))

        for r in table.expired():
            node.log.info(fmt("TIMEOUT", msg_id=r.msg_id, msg_type=MSG_PROBE,
                              src=node.vaddr, dst=r.dst, next_hop=nh, hop="-",
                              extra="reason=no_echo"))

        time.sleep(interval)

    done = sum(1 for r in table._by_id.values() if r.done)
    node.log.info(fmt("SUMMARY", msg_type=MSG_PROBE, src=node.vaddr, dst=dst_vaddr,
                      extra=f"sent={count} received={done} lost={count-done}"))


def run_reliable(node, dst_vaddr: str, count: int, min_gap: float, ack_timeout: float):
    # Send `count` numbered messages via Gabbi's ReliableSender using our adapter.
    from reliable import ReliableSender

    network = NetworkAdapter(node, dst_vaddr)
    # min_gap is my speed limit, so both of my senders can use the same one
    sender = ReliableSender(network, timeout=ack_timeout, max_retries=5, min_gap=min_gap)
    messages = [f"msg-{i}".encode() for i in range(count)]
    run_id = int(time.time()) % (2**32)

    result = sender.send_all(dst_vaddr, run_id, messages)

    node.log.info(f"RELIABLE result success={result.success} "
                  f"acked={result.delivered_acked}/{result.total_msgs} "
                  f"retx={result.retransmissions} elapsed={result.elapsed:.2f}s "
                  f"reason={result.reason}")


def run_reliable_receiver(node):
    # I wait for numbered messages and keep each one once, in order
    from reliable import ReliableReceiver
    network = NetworkAdapter(node, None)
    receiver = ReliableReceiver(network, linger=2.0, idle_timeout=30.0)
    receiver.run()
    node.log.info(f"RELIABLE receiver done complete={receiver.complete} "
                  f"delivered={len(receiver.delivered)} duplicates={receiver.duplicates}")


def run_best_effort(node, dst_vaddr: str, count: int, min_gap: float):
    # I send each numbered message ONE time: no ACKs and no resends (my baseline)
    from reliable import BestEffortSender

    network = NetworkAdapter(node, dst_vaddr)
    sender = BestEffortSender(network, min_gap=min_gap)
    messages = [f"msg-{i}".encode() for i in range(count)]
    run_id = int(time.time()) % (2**32)

    result = sender.send_all(dst_vaddr, run_id, messages)

    node.log.info(f"BESTEFFORT result sent={result.data_sent}/{result.total_msgs} "
                  f"elapsed={result.elapsed:.2f}s")


def run_best_effort_receiver(node, count: int, observe_time: float):
    # I listen for a fixed time (never forever), keep each message once, then report
    from reliable import BestEffortReceiver

    network = NetworkAdapter(node, None)
    receiver = BestEffortReceiver(network, observe_time=observe_time)
    receiver.run()
    got = len(receiver.delivered)
    node.log.info(f"BESTEFFORT receiver done delivered={got}/{count} "
                  f"fraction={got / count:.2f}")
    

def main():
    # Entry point: choose echo / probe / reliable mode from CLI args.
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--mode", choices=["echo", "probe", "reliable", "reliable-recv", "best-effort", "best-effort-recv"], required=True)
    ap.add_argument("--mode", choices=["echo", "probe", "reliable", "reliable-recv"], required=True)
    ap.add_argument("--drop-once", action="append", default=[], help="TYPE:ID | TYPE:* | TYPE:last (repeatable)")
    ap.add_argument("--port", type=int, default=None, help="Override UDP port (e.g., 0 for random)")
    ap.add_argument("--dst", help="destination virtual address (probe/reliable)")
    ap.add_argument("--count", type=int, default=5)
    ap.add_argument("--interval", type=float, default=1.0)
    ap.add_argument("--timeout", type=float, default=3.0)
    ap.add_argument("--min-gap", type=float, default=0.02)
    ap.add_argument("--ack-timeout", type=float, default=0.5)
    ap.add_argument("--observe", type=float, default=5.0)
    ap.add_argument("--drop-once", nargs="*", default=[])
    args = ap.parse_args()

    node = open_node(args.config, args.name, seed=args.seed, drop_once=args.drop_once, port=args.port)

    for item in args.drop_once:
        kind, number = item.split(":")
        node.drop_once.add((kind, int(number)))

    if args.mode == "echo":
        try:
            while True:
                got = node.recv_packet(timeout=0.2)

                if got is not None:
                    try:
                        echo_responder(node)(*got)

                    except Exception as e:
                        node.log.exception(f"handler error: {e}")

        except KeyboardInterrupt:
            pass

    elif args.mode == "probe":
        run_probes(node, args.dst, args.count, args.interval, args.timeout)

    elif args.mode == "reliable":
        run_reliable(node, args.dst, args.count, args.min_gap, args.ack_timeout)
    elif args.mode == "reliable-recv":
        from reliable import ReliableReceiver
        from netnode import NetworkAdapter
        net = NetworkAdapter(node)          # receive-only; no dst needed
        rcv = ReliableReceiver(net, linger=2.0, idle_timeout=30.0)
        rcv.run()
        node.log.info(fmt("RELIABLE_RECV", src=node.vaddr,
                          extra=f"delivered={len(rcv.delivered)} "
                                f"dup={rcv.duplicates} complete={rcv.complete}"))

    elif args.mode == "reliable-recv":
        run_reliable_receiver(node)

    elif args.mode == "best-effort":
        run_best_effort(node, args.dst, args.count, args.min_gap)

    elif args.mode == "best-effort-recv":
        run_best_effort_receiver(node, args.count, args.observe)

if __name__ == "__main__":
    main()