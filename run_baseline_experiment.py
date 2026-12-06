"""
Core baseline measurements (project Section 6.2) on the real mini internet.

4 conditions on the A<->B link (both directions):
    delay 0 ms or 50 ms   x   loss 0% or 5%
Each condition runs 3 times (seeds 1, 2, 3) with the SAME 20 probes,
same path (upper, A-B-D), same probe interval and same response timeout.
Probes are sent once each (no resends), so a lost probe or echo is a timeout.

For every run I record: fraction of probes that got their echo, the
round-trip time (RTT) of the successful ones, and the timeout count.
RTT = from sending the probe until its echo comes back (both directions),
measured with a monotonic clock at H1.

Raw results:      results_baseline.csv  (one row per run)
Summary results:  results_baseline_summary.csv  (mean and range per condition)
Logs:             logs/baseline/<condition>_seed<N>/

To run it: python run_baseline_experiment.py
"""

import csv
import os
import re
import statistics
import time

from launch import start, start_routers, stop_all, read
from run_core_tests import make_config

BASE_CONFIG = "topology.json"
DST = "10.0.0.2"       # H2
COUNT = 20             # probes per run
INTERVAL = 0.2         # seconds between probes
TIMEOUT = 1.0          # response timeout, long enough for the 50 ms delay (RTT about 100 ms)
DELAYS_MS = [0, 50]    # added delay on A<->B, each direction
LOSSES = [0.0, 0.05]   # random loss on A<->B, each direction
SEEDS = [1, 2, 3]


def run_once(delay, loss, seed):
    # one run: fresh routers + H2 echo + H1 probing, then read H1's log
    tag = f"delay{delay}_loss{int(loss * 100)}_seed{seed}"
    folder = os.path.join("logs", "baseline", tag)
    os.makedirs(folder, exist_ok=True)
    cfg = make_config(BASE_CONFIG, os.path.join(folder, "config.json"), "A", "B",
                      delay_ms=delay, loss=loss)
    procs = start_routers(cfg, folder, seed=seed)
    try:
        procs.append(start("host.py", cfg, "H2", os.path.join(folder, "H2.log"), ["--mode", "echo"]))
        time.sleep(0.5)
        h1 = start("host.py", cfg, "H1", os.path.join(folder, "H1.log"),
                   ["--mode", "probe", "--dst", DST, "--count", str(COUNT),
                    "--interval", str(INTERVAL), "--timeout", str(TIMEOUT)])
        procs.append(h1)
        h1.wait(timeout=120)
    finally:
        stop_all(procs)

    log = read(os.path.join(folder, "H1.log"))
    rtts = [float(x) for x in re.findall(r"event=ECHO_MATCH .*rtt_ms=([\d.]+)", log)]
    timeouts = len(re.findall(r"event=TIMEOUT ", log))
    return {"delay_ms": delay, "loss": loss, "seed": seed, "sent": COUNT,
            "received": len(rtts), "success_fraction": round(len(rtts) / COUNT, 3),
            "timeouts": timeouts,
            "mean_rtt_ms": round(statistics.mean(rtts), 2) if rtts else "",
            "min_rtt_ms": round(min(rtts), 2) if rtts else "",
            "max_rtt_ms": round(max(rtts), 2) if rtts else ""}


def main():
    rows, summary = [], []
    print(f"{'delay':<7}{'loss':<6}{'seed':<6}{'success':<9}{'timeouts':<10}{'mean RTT (ms)'}")
    for delay in DELAYS_MS:
        for loss in LOSSES:
            group = []
            for seed in SEEDS:
                r = run_once(delay, loss, seed)
                group.append(r)
                rows.append(r)
                print(f"{delay:<7}{loss:<6.0%}{seed:<6}{r['success_fraction']:<9}{r['timeouts']:<10}{r['mean_rtt_ms']}")
            # mean and spread (range) across the 3 runs. I keep every run, even bad ones.
            succ = [g["success_fraction"] for g in group]
            rtt = [g["mean_rtt_ms"] for g in group if g["mean_rtt_ms"] != ""]
            tout = [g["timeouts"] for g in group]
            s = {"delay_ms": delay, "loss": loss, "runs": len(group),
                 "success_mean": round(statistics.mean(succ), 3),
                 "success_min": min(succ), "success_max": max(succ),
                 "rtt_mean_ms": round(statistics.mean(rtt), 2),
                 "rtt_min_ms": min(rtt), "rtt_max_ms": max(rtt),
                 "timeouts_mean": round(statistics.mean(tout), 2),
                 "timeouts_min": min(tout), "timeouts_max": max(tout)}
            summary.append(s)
            print(f"  mean: success={s['success_mean']} (range {s['success_min']}-{s['success_max']}) "
                  f"rtt={s['rtt_mean_ms']} ms (range {s['rtt_min_ms']}-{s['rtt_max_ms']}) "
                  f"timeouts={s['timeouts_mean']}")

    with open("results_baseline.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    with open("results_baseline_summary.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(summary[0].keys()))
        w.writeheader()
        w.writerows(summary)


if __name__ == "__main__":
    main()