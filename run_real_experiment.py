"""
My Track B comparison on the REAL mini internet: best effort vs stop and wait.

For each loss level (0% and 5%) and each mode, I run 3 times (seeds 1, 2, 3).
Every run starts fresh routers and hosts, sends the same 20 messages, and I read
the numbers out of the log files.

I put the loss on the A<->B link (both directions), so data AND ACKs can be lost.
Close all other router/host terminals first, or the ports will already be in use.

To run it: python run_real_experiment.py
"""

import csv
import json
import os
import re
import statistics
import subprocess
import sys
import time

# settings I keep the SAME for every run
BASE_CONFIG = "topology.json" # the config I start from
TEST_CONFIG = "topology_experiment.json" # the copy I change the loss in
DST = "10.0.0.2" # H2's virtual address
COUNT = 20 # same 20 messages every time
LOSS_LEVELS = [0.0, 0.05] # 0% and 5% loss
RUNS = 3 # repeats of each condition
DELAY_MS = 20 # added delay on the A<->B link (each direction), same for every run
MIN_GAP = 0.02 # my speed limit for BOTH senders (at most 50 messages per second)
ACK_TIMEOUT = 0.5 # stop and wait resends after this long
OBSERVE = 4.0 # best effort receiver listens this long

os.makedirs("logs", exist_ok=True)


def make_config(loss):
    # copy the topology and put my loss/delay on the A<->B link
    with open(BASE_CONFIG) as f:
        cfg = json.load(f)
    for link in cfg["links"]:
        if link["a"] == "A" and link["b"] == "B":
            link["loss"] = loss
            link["delay_ms"] = DELAY_MS
    with open(TEST_CONFIG, "w") as f:
        json.dump(cfg, f, indent=2)


def start(script, name, seed, extra, logfile):
    # start one router/host in the background, writing its log to a file
    out = open(logfile, "w")
    cmd = [sys.executable, script, "--config", TEST_CONFIG, "--name", name, "--seed", str(seed)] + extra
    # all 6 processes of one run share a run id in their logs (like "stop-and-wait_loss5_seed1")
    env = dict(os.environ, RUN_ID=os.path.basename(logfile).rsplit("_", 1)[0])
    proc = subprocess.Popen(cmd, stdout=out, stderr=subprocess.STDOUT, env=env)
    out.close() # the new process keeps its own copy of the file
    return proc


def read(path):
    # get the whole text of a log file
    with open(path) as f:
        return f.read()


def run_once(mode, loss, seed):
    # runs ONE transfer on the real network and gives back its numbers
    make_config(loss)
    tag = f"{mode.replace(' ', '-')}_loss{int(loss * 100)}_seed{seed}"
    # each router/host gets its own seed (all made from the run's seed)
    seeds = {"A": seed, "B": seed + 100, "C": seed + 200, "D": seed + 300}
    procs = []

    if mode == "best effort":
        recv_args = ["--mode", "best-effort-recv", "--count", str(COUNT), "--observe", str(OBSERVE)]
        send_args = ["--mode", "best-effort", "--dst", DST, "--count", str(COUNT), "--min-gap", str(MIN_GAP)]
    else:
        recv_args = ["--mode", "reliable-recv"]
        send_args = ["--mode", "reliable", "--dst", DST, "--count", str(COUNT), "--min-gap", str(MIN_GAP), "--ack-timeout", str(ACK_TIMEOUT)]

    try:
        # routers first, and give them a moment to start
        for name in ("A", "B", "C", "D"):
            procs.append(start("router.py", name, seeds[name], [], f"logs/{tag}_{name}.log"))
        time.sleep(1.0)
        # receiver next, then the sender
        receiver = start("host.py", "H2", seed + 400, recv_args, f"logs/{tag}_H2.log")
        procs.append(receiver)
        time.sleep(0.5)
        sender = start("host.py", "H1", seed + 500, send_args, f"logs/{tag}_H1.log")
        procs.append(sender)
        # wait for the sender to finish, then give the receiver time to finish
        sender.wait(timeout=90)
        try:
            receiver.wait(timeout=45)
        except subprocess.TimeoutExpired:
            pass
    finally:
        # always stop everything, even if something went wrong
        for p in procs:
            if p.poll() is None:
                p.kill()
        time.sleep(0.3)

    # read my numbers out of the host logs
    sender_log = read(f"logs/{tag}_H1.log")
    receiver_log = read(f"logs/{tag}_H2.log")

    if mode == "best effort":
        s = re.search(r"BEST-EFFORT result success=\w+ sent=\d+ elapsed=([\d.]+)s", sender_log)
        r = re.search(r"BEST-EFFORT receiver done delivered=(\d+)", receiver_log)
        delivered = int(r.group(1)) if r else 0
        retx = 0  # best effort never resends
        elapsed = float(s.group(1)) if s else 0.0
    else:
        s = re.search(r"acked=(\d+)/\d+ retx=(\d+) elapsed=([\d.]+)s", sender_log)
        r = re.search(r"RELIABLE receiver done complete=\w+ delivered=(\d+)", receiver_log)
        acked = int(s.group(1)) if s else 0
        # if the receiver line is missing, I fall back to how many ACKs the sender got
        delivered = int(r.group(1)) if r else acked
        retx = int(s.group(2)) if s else 0
        elapsed = float(s.group(3)) if s else 0.0

    return {"mode": mode, "loss": loss, "seed": seed,
            "delivered": delivered / COUNT,
            "complete": delivered == COUNT,
            "retx": retx, "elapsed": elapsed}


def main():
    print(f"{'mode':<14}{'loss':<6}{'seed':<6}{'delivered':<11}{'complete':<10}{'retx':<6}{'elapsed (s)'}")
    all_rows = []
    for loss in LOSS_LEVELS:
        for mode in ("best effort", "stop and wait"):
            rows = []
            for seed in range(1, RUNS + 1):
                row = run_once(mode, loss, seed)
                rows.append(row)
                all_rows.append(row)
                print(f"{mode:<14}{loss:<6.0%}{seed:<6}{row['delivered']:<11.2f}"
                      f"{str(row['complete']):<10}{row['retx']:<6}{row['elapsed']:.2f}")
            # one summary line for these 3 runs (I keep failed runs in the numbers)
            times = [r["elapsed"] for r in rows]
            print(f"  average: delivered={statistics.mean(r['delivered'] for r in rows):.2f} "
                  f"retx={statistics.mean(r['retx'] for r in rows):.1f} "
                  f"elapsed={statistics.mean(times):.2f}s (range {min(times):.2f} to {max(times):.2f}s)")

    # save the raw results so I can submit them
    with open("results_real.csv", "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(all_rows[0].keys()))
        writer.writeheader()
        writer.writerows(all_rows)


if __name__ == "__main__":
    main()