# router.py - forwarding router. Delegates all forwarding logic to forwarding.py.

import argparse

from forwarding import ForwardingError, ForwardingTable, prepare_forward
from netnode import open_node
from logfields import fmt


def main():
    # Parse args, build the ForwardingTable, then loop receiving and forwarding.
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--drop-once", action="append", default=[])
    args = ap.parse_args()

    node = open_node(args.config, args.name, seed=args.seed, drop_once=args.drop_once)

    # Build the ForwardingTable object using Isabelle's class.
    table = ForwardingTable(
        node.cfg.forwarding_table(node.name),
        set(node.cfg.neighbors(node.name)),
    )

    def handle(src_name: str, pkt):
        # Handle one inbound packet: drop, forward, or log an error.
        node.log.info(fmt("RECV", msg_id=pkt.msg_id, msg_type=pkt.msg_type,
                          src=pkt.src, dst=pkt.dst, hop=pkt.hop_limit,
                          extra=f"from={src_name}"))

        # Packet addressed to the router itself is not valid for forwarding.
        if pkt.dst == node.vaddr:
            node.log.warning(fmt("DROP", msg_id=pkt.msg_id, msg_type=pkt.msg_type,
                                 src=pkt.src, dst=pkt.dst, hop=pkt.hop_limit,
                                 extra="reason=addressed_to_router"))
            return

        try:
            next_hop, forwarded = prepare_forward(pkt, table)

        except ForwardingError as e:
            # I turn the error into one short reason word so logs are easy to search
            text = str(e)
            if "Hop limit" in text:
                reason = "hop_limit_exceeded"
            elif "No forwarding entry" in text:
                reason = "unknown_destination"
            else:
                reason = "invalid_next_hop"
            node.log.info(fmt("DROP", msg_id=pkt.msg_id, msg_type=pkt.msg_type,
                              src=pkt.src, dst=pkt.dst, hop=pkt.hop_limit,
                              extra=f"reason={reason}"))
            return

        node.log.info(fmt("FORWARD", msg_id=pkt.msg_id, msg_type=pkt.msg_type,
                          src=pkt.src, dst=pkt.dst, next_hop=next_hop,
                          hop=forwarded.hop_limit, extra=f"hop_in={pkt.hop_limit}"))

        node.send_packet(next_hop, forwarded, msg_id=pkt.msg_id)

    try:
        while True:
            got = node.recv_packet(timeout=0.1)

            if got is not None:
                try:
                    handle(*got)

                except Exception as e:
                    node.log.exception(f"handler error: {e}")

    except KeyboardInterrupt:
        node.log.info("shutting down")


if __name__ == "__main__":
    main()