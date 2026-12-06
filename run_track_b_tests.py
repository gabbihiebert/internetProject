"""
My Track B acceptance tests on the REAL mini internet (not the pretend network).

The project asks me to show 4 things for stop-and-wait:
  1. no loss: every message arrives once, in order, with no duplicates
  2. one data message is dropped on purpose -> I resend it and still finish
  3. the ACK for the FINAL message is dropped -> the receiver is still listening
     (lingering), sees the resent last message, ACKs it again, and I finish
  4. the destination is unreachable -> I give up after my retry limit
     (a bounded failure, not an endless wait)

Each test starts 4 fresh routers + the hosts, saves every log in
logs/trackb/<test name>/, and checks the hosts' final log lines.
Close any other router/host terminals first, or the ports will be in use.

To run it: python run_track_b_tests.py
"""

import os
import re
import time

from launch import start, start_routers, stop_all, read, grep

CONFIG = "topology.json"
DST = "10.0.0.2" # H2's virtual address
COUNT = 10 # messages per test (seq 0 to 9)
LAST = COUNT - 1 # the final message number


def run_test(name, sender_extra=None, receiver_extra=None, start_receiver=True):
    # one test: routers, then the receiver H2, then the sender H1
    folder = os.path.join("logs", "trackb", name)
    os.makedirs(folder, exist_ok=True)
    procs = start_routers(CONFIG, folder)
    try:
        if start_receiver:
            recv = start("host.py", CONFIG, "H2", os.path.join(folder, "H2.log"),
                         ["--mode", "reliable-recv"] + (receiver_extra or []))
            procs.append(recv)
            time.sleep(0.5)
        send = start("host.py", CONFIG, "H1", os.path.join(folder, "H1.log"),
                     ["--mode", "reliable", "--dst", DST, "--count", str(COUNT)] + (sender_extra or []))
        procs.append(send)
        send.wait(timeout=60)
        if start_receiver:
            recv.wait(timeout=40) # the receiver lingers 2 s after the last message, then stops
    finally:
        stop_all(procs)
    return folder


def sender_result(folder):
    # pull success / acked / retx / elapsed out of the sender's last line
    m = re.search(r"RELIABLE result success=(\w+) acked=(\d+)/\d+ retx=(\d+) elapsed=([\d.]+)s",
                  read(os.path.join(folder, "H1.log")))
    if not m:
        return None
    return {"success": m.group(1) == "True", "acked": int(m.group(2)),
            "retx": int(m.group(3)), "elapsed": float(m.group(4))}


def receiver_result(folder):
    # pull complete / delivered / duplicates / in_order out of the receiver's last line
    m = re.search(r"RELIABLE receiver done complete=(\w+) delivered=(\d+) duplicates=(\d+) in_order=(\w+)",
                  read(os.path.join(folder, "H2.log")))
    if not m:
        return None
    return {"complete": m.group(1) == "True", "delivered": int(m.group(2)),
            "duplicates": int(m.group(3)), "in_order": m.group(4) == "True"}


def all_arrived(r):
    # every message kept exactly once, in order
    return r is not None and r["complete"] and r["delivered"] == COUNT and r["in_order"]


def main():
    results = []

    # 1. no loss
    f = run_test("1_no_loss")
    s, r = sender_result(f), receiver_result(f)
    ok = s is not None and s["success"] and s["retx"] == 0 and all_arrived(r) and r["duplicates"] == 0
    results.append(("1 no loss: all 10 arrive once, in order", ok, s, r))

    # 2. H1 loses data message 3 one time (before it even leaves H1)
    f = run_test("2_drop_data", sender_extra=["--drop-once", "RDATA:3"])
    s, r = sender_result(f), receiver_result(f)
    dropped = grep(os.path.join(f, "H1.log"), "reason=drop_once")
    resent = grep(os.path.join(f, "H1.log"), "seq=3 attempt=2")
    ok = (s is not None and s["success"] and s["retx"] == 1 and all_arrived(r)
          and r["duplicates"] == 0 and dropped and resent)
    results.append(("2 drop data seq 3: resent once, all arrive", ok, s, r))

    # 3. H2 loses its ACK for the FINAL message one time
    f = run_test("3_drop_last_ack", receiver_extra=["--drop-once", f"RACK:{LAST}"])
    s, r = sender_result(f), receiver_result(f)
    dropped = grep(os.path.join(f, "H2.log"), "reason=drop_once")
    ok = (s is not None and s["success"] and s["retx"] == 1 and all_arrived(r)
          and r["duplicates"] == 1 and dropped)
    results.append((f"3 drop final ACK (seq {LAST}): duplicate re-ACKed, sender finishes", ok, s, r))

    # 4. no receiver running at H2 -> nothing ever comes back
    f = run_test("4_unreachable", start_receiver=False)
    s = sender_result(f)
    ok = s is not None and not s["success"] and s["acked"] == 0 and s["elapsed"] < 10
    results.append(("4 unreachable: sender gives up after retry limit", ok, s, None))

    # print and save a small summary
    lines = []
    for title, ok, s, r in results:
        lines.append(f"{'PASS' if ok else 'FAIL'}  {title}")
        lines.append(f"      sender:   {s}")
        if r is not None:
            lines.append(f"      receiver: {r}")
    text = "\n".join(lines)
    print(text)
    with open("results_trackb_tests.txt", "w") as out:
        out.write(text + "\n")


if __name__ == "__main__":
    main()