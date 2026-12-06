"""
launch.py - small helpers my test and experiment scripts share.

They start routers and hosts as separate background processes (exactly the
same commands you would type in separate terminals), write each one's log
to a file, and stop them all at the end.
"""

import os
import subprocess
import sys
import time

ROUTERS = ["A", "B", "C", "D"]


def start(script, config, name, logfile, extra=None, seed=None):
    # start one router or host in the background, writing its log to a file.
    # every process in the same folder gets the same RUN_ID, so their logs share one run id
    cmd = [sys.executable, script, "--config", config, "--name", name]
    if seed is not None:
        cmd += ["--seed", str(seed)]
    cmd += extra or []
    env = dict(os.environ, RUN_ID=os.path.basename(os.path.dirname(logfile)) or "run")
    out = open(logfile, "w")
    proc = subprocess.Popen(cmd, stdout=out, stderr=subprocess.STDOUT, env=env)
    out.close() # the new process keeps its own copy of the file
    return proc


def start_routers(config, folder, router_extra=None, seed=1):
    # start all 4 routers and give them a moment to open their sockets
    # router_extra lets me give one router extra options, like {"A": ["--drop-once", "PROBE:*"]}
    router_extra = router_extra or {}
    procs = []
    for i, name in enumerate(ROUTERS):
        procs.append(start("router.py", config, name, os.path.join(folder, f"{name}.log"),
                           router_extra.get(name), seed=seed + 100 * i))
    time.sleep(1.0)
    return procs


def stop_all(procs):
    # stop every process that is still running
    for p in procs:
        if p.poll() is None:
            p.terminate()
    time.sleep(0.3)
    for p in procs:
        if p.poll() is None:
            p.kill()


def read(path):
    # get the whole text of a log file ("" if it is missing)
    if not os.path.exists(path):
        return ""
    with open(path) as f:
        return f.read()


def grep(path, word):
    # return the log lines that contain a word
    return [line for line in read(path).splitlines() if word in line]