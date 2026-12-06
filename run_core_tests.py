"""
Core acceptance scenarios (project Section 6.1) on the real mini internet.

  1. Multihop: 20 probes each way (H1->H2 and H2->H1), all echoes match.
     I also trace one request + its echo through every router on the path.
  2. Configurable paths: upper path (A-B-D) with topology.json, lower path
     (A-C-D) with topology_lower.json. I check every SEND goes to a configured neighbor.
  3. Hop limit: topology_loop.json makes A and B bounce the packet back and
     forth. It must be dropped after a bounded number of hops.
  4. Error handling: unknown destination, invalid (garbage) packet, and a
     missing response (H2 not running). Routers keep running; H1 times out.
  5. Loss and delay: one forced drop, random loss with a seed, and a 300 ms delay.
     Logs show the difference between a DROPPED probe and a LATE echo.

All logs go in logs/core/<scenario>/. The summary goes in results_core_tests.txt.
Close any other router/host terminals first, or the ports will be in use.

To run it: python run_core_tests.py
"""

import json
import os
import re
import socket
import time

import config as C
from launch import start, start_routers, stop_all, read, grep, ROUTERS

H1, H2 = "10.0.0.1", "10.0.0.2"
results = []  # (PASS/FAIL, title, details)


def folder_for(name):
    # each scenario gets its own log folder
    f = os.path.join("logs", "core", name)
    os.makedirs(f, exist_ok=True)
    return f


def probe_run(cfg_path, name, prober, target_name, dst, count, timeout=1.0, interval=0.1,
              router_extra=None, start_target=True, prober_extra=None):
    # routers + an echo host + a probing host. Returns the log folder.
    f = folder_for(name)
    procs = start_routers(cfg_path, f, router_extra)
    try:
        if start_target:
            procs.append(start("host.py", cfg_path, target_name, os.path.join(f, f"{target_name}.log"),
                               ["--mode", "echo"]))
            time.sleep(0.5)
        p = start("host.py", cfg_path, prober, os.path.join(f, f"{prober}.log"),
                  ["--mode", "probe", "--dst", dst, "--count", str(count),
                   "--timeout", str(timeout), "--interval", str(interval)] + (prober_extra or []))
        procs.append(p)
        p.wait(timeout=120)
        time.sleep(0.5)  # let late packets finish
        # every router should still be running (nothing crashed)
        alive = all(pr.poll() is None for pr in procs[:4])
    finally:
        stop_all(procs)
    return f, alive


def summary(path):
    # read "received=X" and "sent=Y" from the prober's SUMMARY line
    m = re.search(r"event=SUMMARY .*sent=(\d+) received=(\d+)", read(path))
    return (int(m.group(1)), int(m.group(2))) if m else (0, 0)


def routers_that_forwarded(folder, msg_id):
    # which routers logged a FORWARD for this message id
    return [r for r in ROUTERS if grep(os.path.join(folder, f"{r}.log"), f"event=FORWARD msg_id={msg_id} ")]


def save_trace(folder, msg_id, outfile):
    # collect every log line (all devices) about one message id, sorted by time
    lines = []
    for name in ["H1"] + ROUTERS + ["H2"]:
        lines += grep(os.path.join(folder, f"{name}.log"), f"msg_id={msg_id} ")
    lines.sort(key=lambda line: line[:23])  # sort by the timestamp only
    with open(outfile, "w") as out:
        out.write("\n".join(lines) + "\n")
    return lines


def sends_only_to_neighbors(folder, cfg_path):
    # every SEND / SEND_FLUSH / SEND_DELAYED in every log must go to a configured neighbor
    cfg = C.load(cfg_path)
    for name in ["H1", "H2"] + ROUTERS:
        for line in read(os.path.join(folder, f"{name}.log")).splitlines():
            m = re.search(r"dev=(\w+) .*event=SEND\w* .*next_hop=(\w+)", line)
            if m and m.group(2) not in cfg.neighbors(m.group(1)):
                return False
    return True


def first_echo_id(path):
    # the msg_id of the first matched echo in a prober log
    m = re.search(r"event=ECHO_MATCH msg_id=(\d+)", read(path))
    return m.group(1) if m else None


def record(ok, title, details):
    results.append(("PASS" if ok else "FAIL", title, details))


def make_config(base, out, a, b, **cond):
    # copy a topology file and set loss/delay on the a<->b link
    with open(base) as fh:
        cfg = json.load(fh)
    for link in cfg["links"]:
        if {link["a"], link["b"]} == {a, b}:
            link.update(cond)
    with open(out, "w") as fh:
        json.dump(cfg, fh, indent=2)
    return out


def send_raw_from_h1(data, cfg_path="topology.json"):
    # pretend to be H1 (use H1's real UDP port) and send raw bytes to router A
    cfg = C.load(cfg_path)
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind(cfg.endpoint("H1"))
    s.sendto(data, cfg.endpoint("A"))
    s.close()


def scenario1():
    # H1 -> H2, 20 probes, upper path
    f, alive = probe_run("topology.json", "1_multihop_h1_to_h2", "H1", "H2", H2, 20)
    sent, got = summary(os.path.join(f, "H1.log"))
    mid = first_echo_id(os.path.join(f, "H1.log"))
    trace = save_trace(f, mid, os.path.join(f, "trace_one_probe.txt")) if mid else []
    path = routers_that_forwarded(f, mid) if mid else []
    payload_ok = bool(grep(os.path.join(f, "H1.log"), "event=ECHO_MATCH"))
    record(sent == 20 and got == 20 and path == ["A", "B", "D"] and alive,
           "1a multihop H1->H2: 20/20 echoes, trace through A,B,D",
           f"sent={sent} received={got} routers_on_path={path} trace_lines={len(trace)} "
           f"(see {f}/trace_one_probe.txt)")

    # H2 -> H1, 20 probes (exchanges started by either host)
    f, alive = probe_run("topology.json", "1_multihop_h2_to_h1", "H2", "H1", H1, 20)
    sent, got = summary(os.path.join(f, "H2.log"))
    record(sent == 20 and got == 20 and alive,
           "1b multihop H2->H1: 20/20 echoes", f"sent={sent} received={got}")


def scenario2():
    for cfg_path, name, want in [("topology.json", "2_upper_path", ["A", "B", "D"]),
                                 ("topology_lower.json", "2_lower_path", ["A", "C", "D"])]:
        f, alive = probe_run(cfg_path, name, "H1", "H2", H2, 5)
        sent, got = summary(os.path.join(f, "H1.log"))
        mid = first_echo_id(os.path.join(f, "H1.log"))
        path = routers_that_forwarded(f, mid) if mid else []
        if mid:
            save_trace(f, mid, os.path.join(f, "trace_one_probe.txt"))
        neigh = sends_only_to_neighbors(f, cfg_path)
        record(got == sent == 5 and path == want and neigh,
               f"2 {name}: path {'-'.join(want)}, sends only to neighbors",
               f"received={got}/{sent} routers_on_path={path} only_neighbors={neigh}")


def scenario3():
    f, alive = probe_run("topology_loop.json", "3_hop_limit_loop", "H1", "H2", H2, 1, timeout=2.0)
    drops = grep(os.path.join(f, "A.log"), "reason=hop_limit_exceeded") + \
        grep(os.path.join(f, "B.log"), "reason=hop_limit_exceeded")
    forwards = len(grep(os.path.join(f, "A.log"), "event=FORWARD")) + \
        len(grep(os.path.join(f, "B.log"), "event=FORWARD"))
    timeouts = grep(os.path.join(f, "H1.log"), "event=TIMEOUT")
    record(len(drops) == 1 and forwards <= 16 and len(timeouts) == 1 and alive,
           "3 forwarding loop A<->B: dropped after a bounded number of hops, H1 times out",
           f"forward_hops={forwards} (start hop limit 16) hop_limit_drops={len(drops)} "
           f"h1_timeouts={len(timeouts)}")


def scenario4():
    f = folder_for("4_errors")
    procs = start_routers("topology.json", f)
    try:
        # (a) unknown destination and (b) garbage bytes, both sent "from H1" to router A
        send_raw_from_h1(b"10.0.0.1|10.9.9.9|16|PROBE|777|hello")
        send_raw_from_h1(b"this is not a packet")
        time.sleep(0.5)
        unknown = grep(os.path.join(f, "A.log"), "reason=unknown_destination")
        bad = grep(os.path.join(f, "A.log"), "reason=malformed_packet")

        # (c) missing response: H2 is not running, so H1's probes get no echo
        p = start("host.py", "topology.json", "H1", os.path.join(f, "H1.log"),
                  ["--mode", "probe", "--dst", H2, "--count", "3", "--timeout", "1.0", "--interval", "0.1"])
        p.wait(timeout=30)
        sent, got = summary(os.path.join(f, "H1.log"))
        timeouts = grep(os.path.join(f, "H1.log"), "event=TIMEOUT")
        alive = all(pr.poll() is None for pr in procs)
    finally:
        stop_all(procs)
    record(bool(unknown), "4a unknown destination: router A logs and drops it", unknown[0] if unknown else "missing")
    record(bool(bad), "4b invalid packet: router A logs and drops it", bad[0] if bad else "missing")
    record(got == 0 and len(timeouts) == 3 and alive,
           "4c missing response: H1 times out 3 times, all routers still running",
           f"received={got}/{sent} timeouts={len(timeouts)} routers_alive={alive}")


def scenario5():
    cfg_dir = folder_for("5_configs")

    # (a) one forced drop: router B drops the first PROBE it would forward
    f, alive = probe_run("topology.json", "5a_forced_drop", "H1", "H2", H2, 3,
                         router_extra={"B": ["--drop-once", "PROBE:*"]})
    drop = grep(os.path.join(f, "B.log"), "reason=drop_once")
    sent, got = summary(os.path.join(f, "H1.log"))
    record(len(drop) == 1 and got == 2,
           "5a forced drop at B: 1 probe lost (DROP in B's log), H1 gets 2/3",
           f"received={got}/{sent} drop_line={drop[0] if drop else 'missing'}")

    # (b) random loss: 30% on A<->B with a fixed seed (high, so drops surely show up)
    cfg = make_config("topology.json", os.path.join(cfg_dir, "loss30.json"), "A", "B", loss=0.3)
    f, alive = probe_run(cfg, "5b_random_loss", "H1", "H2", H2, 20)
    drops = grep(os.path.join(f, "A.log"), "reason=injected_loss") + \
        grep(os.path.join(f, "B.log"), "reason=injected_loss")
    sent, got = summary(os.path.join(f, "H1.log"))
    record(len(drops) > 0 and got < 20 and got + len(drops) >= 20,
           "5b random loss 30% on A<->B (seeded): drops logged, matching timeouts",
           f"received={got}/{sent} injected_drops={len(drops)} (a probe OR its echo can be dropped)")

    # (c) delay: 300 ms each way on A<->B, so the round trip is about 600 ms
    # short timeout (0.4 s): the echo still arrives, but LATE -> TIMEOUT then LATE_ECHO, and no DROP
    f, alive = probe_run("topology_scenario5.json", "5c_delay_late", "H1", "H2", H2, 3,
                         timeout=0.4, interval=0.5)
    late = grep(os.path.join(f, "H1.log"), "event=LATE_ECHO")
    any_drop = any(grep(os.path.join(f, f"{r}.log"), "event=DROP") for r in ROUTERS)
    record(len(late) == 3 and not any_drop,
           "5c 300 ms delay, 0.4 s timeout: echoes come back LATE (no DROP anywhere)",
           f"late_echoes={len(late)} any_router_drop={any_drop}")

    # long timeout (2 s): the same delay now just shows up as a bigger RTT
    f, alive = probe_run("topology_scenario5.json", "5d_delay_ok", "H1", "H2", H2, 3, timeout=2.0)
    rtts = [float(x) for x in re.findall(r"event=ECHO_MATCH .*rtt_ms=([\d.]+)", read(os.path.join(f, "H1.log")))]
    record(len(rtts) == 3 and all(590 <= x <= 700 for x in rtts),
           "5d 300 ms delay, 2 s timeout: all echo, RTT about 600 ms",
           f"rtts_ms={rtts}")


def main():
    scenario1()
    scenario2()
    scenario3()
    scenario4()
    scenario5()
    lines = []
    for status, title, details in results:
        lines.append(f"{status}  {title}")
        lines.append(f"      {details}")
    text = "\n".join(lines)
    print(text)
    with open("results_core_tests.txt", "w") as out:
        out.write(text + "\n")


if __name__ == "__main__":
    main()