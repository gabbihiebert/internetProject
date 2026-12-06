# Computer Networks Mini Internet Project

## Overview

This project is a Python-based mini-internet built using UDP sockets.

The project includes:

* 2 end hosts
* 4 routers
* Virtual addresses
* Packet forwarding
* Static forwarding tables
* Packet loss and delay
* Logging and testing

Our team is using **Track B: Reliable Transfer**.

## Team

* Isabelle Cox: reliable transfer (`reliable.py`), Track B tests and experiments
* Gabbi Hiebert: packet format and forwarding (`packet.py`, `forwarding.py`)
* Ali Kaveer: network setup (`config.py`, `netnode.py`, `host.py`, `router.py`, `logfields.py`, `correlation.py`)

Testing, integration and experiments are shared.

## Project Structure

* `config.py`, `netnode.py`, `topology.json`: config loading and validation, UDP sockets, loss/delay
* `host.py`, `router.py`: host (echo, probe, reliable, reliable-recv) and router processes
* `packet.py`: defines the packet format
* `forwarding.py`: manages forwarding logic and definitions
* `reliable.py`: Track B stop-and-wait sender and receiver
* `topology_loop.json`: forwarding loop (hop-limit test)
* `topology_lower.json`: lower path via C
* `test_reliable.py`: tests for the reliable transfer code
* `test_packet.py`: tests for the packet format code
* `test_forwarding.py`: tests for the forwarding code
* `experiment_reliable.py`: best effort vs stop-and-wait comparison (practice run on a pretend network)
* `test_correlation.py`: tests for matching echoes to probes
* `test_netnode.py`: tests for forced drops and delayed-send timing
* `correlation.py`, `logfields.py`: echo matching and the shared log format
* `topology_scenario5.json`: 300 ms delay on the A<->B link
* `launch.py`: helper the test/experiment scripts use to start and stop the 6 processes
* `run_core_tests.py`: core acceptance scenarios 1-5 on the real network
* `run_track_b_tests.py`: Track B acceptance tests on the real network
* `run_baseline_experiment.py`: core baseline (2 delays x 2 loss levels x 3 runs)
* `run_real_experiment.py`: Track B comparison on the real network
* `plot_results.py`: makes the plots in `plots/`
* `results_*.csv`, `results_*.txt`, `logs/`: saved results and raw logs
* `demos/scenario5.sh`: bash demo of a forced drop + a delayed link

## Requirements

* Python 3.10 or newer (only the standard library is needed to run the network)
* `matplotlib`, only for `plot_results.py` (`pip install matplotlib`)
* Git
* Wireshark

## Status

Core network, probe/echo, and Track B reliable transfer are done. All core acceptance scenarios and Track B tests pass, and the baseline and Track B experiments are complete.

## Running the Project

Each part of the network runs in its own terminal window. Open a new terminal for each command below and run it from the project folder.

**Step 1: Start the 4 routers** (one terminal each)

    python router.py --config topology.json --name A
    python router.py --config topology.json --name B
    python router.py --config topology.json --name C
    python router.py --config topology.json --name D

**Step 2: Start host H2** (it answers any message it receives)

    python host.py --config topology.json --name H2 --mode echo

**Step 3: Send 20 test messages from host H1**

    python host.py --config topology.json --name H1 --mode probe --dst 10.0.0.2 --count 20

To probe the other way, run H1 with `--mode echo` and H2 with `--mode probe --dst 10.0.0.1`. On Windows use `py` instead of `python`.

When it finishes, the last log line should end like this: `sent=20 received=20 lost=0 timeouts=0 success_rate=1.000 avg_rtt_ms=...`

### Reliable transfer (Track B)

Stop H2 with Ctrl+C. Keep the routers running. Start the receiver first, then the sender:

    python host.py --config topology.json --name H2 --mode reliable-recv
    python host.py --config topology.json --name H1 --mode reliable --dst 10.0.0.2 --count 10

When it finishes, the sender's last log line should say `success=True acked=10/10 retx=0`.

### Reliable transfer states

Sender (`ReliableSender` in reliable.py):
- SENDING: I sent message N and I am waiting for its ACK.
- If the ACK comes, I move to message N+1. If it times out, I send message N again.
- DONE: every message was ACKed.
- FAILED: I resent one message too many times (the retry limit), so I stop.

Receiver (`ReliableReceiver` in reliable.py):
- WAITING: I am listening for the next message number I expect.
- DELIVERING: I keep each new message once, in order, and ACK it.
  A repeat is not kept again, but I ACK it again in case my first ACK was lost.
- LINGERING: I got the last message, but I keep listening for a few seconds in case
  my last ACK was lost and the sender sends the last message again.
- STOPPED: the linger time ran out (or nothing ever arrived for idle_timeout seconds).

Best-effort baseline (`BestEffortSender` / `BestEffortReceiver`):

- The sender sends each message once and never waits. The receiver listens for a
  fixed observe time, then stops. Nothing is resent, so a lost message stays lost.

Run best-effort:

    python host.py --config topology.json --name H2 --mode best-effort-recv --count 20
    python host.py --config topology.json --name H1 --mode best-effort --dst 10.0.0.2 --count 20

### Other demos

Stop all the routers (Ctrl+C in each), then restart all four with a different config file. For example, `python router.py --config topology_lower.json --name A`.

* `topology_lower.json`: messages take the lower path through Router C
* `topology_loop.json`: messages loop between Routers A and B until the hop limit runs out, so the host times out and the router logs say "reason=hop_limit_exceeded"

### Other Information 

Packet format (text header, then the payload bytes, whole packet must be 1,200 bytes or less):

    src|dst|hop_limit|msg_type|msg_id|payload

Fields Meaning:

    src: Source address of the packet
    dst: Destination address of the packet
    hop_limit: Number of hops the packet has left (hosts send 16)
    msg_type: Type of the message (PROBE, ECHO, RDATA for reliable data, RACK for reliable ACK)
    msg_id: Unique identifier for the message (for Track B it is the sequence number)
    payload: Data carried by the packet

Example probe: `10.0.0.1|10.0.0.2|16|PROBE|796521186|probe-0`

Hop-limit rule: a router drops a packet whose hop limit is 1 or less, otherwise it subtracts one and forwards it.

Logs: every line shows the run, device, time, message ID, type, source, destination, next hop, and hop limit. Every drop says why (like `reason=injected_loss`, `reason=drop_once`, `reason=hop_limit_exceeded`). A reply that comes back after its timeout is logged as `LATE_ECHO`.

Forced drop for testing: add `--drop-once TYPE:ID` to any host or router, like `--drop-once RDATA:3`, or `--drop-once PROBE:*` for the first probe.

## Tests

Unit tests (`test_netnode.py` uses ports 6101-6102):

    python test_packet.py
    python test_forwarding.py
    python test_correlation.py
    python test_netnode.py
    python test_reliable.py

Real-network tests (close all router/host terminals first, each script starts and stops its own processes):

    python run_core_tests.py # core scenarios 1-5  -> results_core_tests.txt, logs/core/
    python run_track_b_tests.py # Track B acceptance  -> results_trackb_tests.txt, logs/trackb/

## Experiments

    python run_baseline_experiment.py   (about 2 min, saves results_baseline.csv)
    python run_real_experiment.py       (about 1 min, saves results_real.csv)
    python plot_results.py              (saves plots/baseline.png and plots/trackb.png)
    python experiment_reliable.py       (same Track B comparison on a pretend network)

### Core baseline results

Setup: 20 probes per run from H1 to H2, loss and delay added on the A-B link, 3 runs per setting.

* No delay, no loss: 100% of probes answered, round trip about 1.5 ms
* No delay, 5% loss: 90% answered (85-95%), round trip about 1.5 ms, about 2 timeouts per run
* 50 ms delay, no loss: 100% answered, round trip about 102 ms
* 50 ms delay, 5% loss: 90% answered (85-95%), round trip about 102 ms, about 2 timeouts per run

5% loss each way means about 0.95 x 0.95 = 90% of probes should make it, which matches.
50 ms of delay each way adds about 100 ms to the round trip.

### Track B results

Setup: 20 messages from H1 to H2, 20 ms delay on the A-B link, at most 50 messages per second, 3 runs per setting.

* Best effort, no loss: all 20 arrived, took 0.38 s
* Stop-and-wait, no loss: all 20 arrived, took 0.85 s
* Best effort, 5% loss: 93% arrived on average, all 20 arrived in only 1 of 3 runs, took 0.38 s
* Stop-and-wait, 5% loss: all 20 arrived every run, about 3 resends, took 2.34 s

Stop-and-wait always gets everything there, but it's slower because it waits for each ACK, and every lost packet costs a 0.5 s timeout.

## Wireshark

1. Start the routers and H2.
2. Capture on the loopback interface (`Loopback: lo0` on Mac, `Adapter for loopback traffic capture` on Windows).
3. Use the filter `udp.port >= 5001 && udp.port <= 5006`
4. Run the H1 probe (or the reliable sender with `--drop-once RDATA:3` to see a resend), then save the capture in a `wireshark/` folder.

UDP ports: H1 5001, A 5002, B 5003, C 5004, D 5005, H2 5006. The packet data starts with our header (`10.0.0.1|10.0.0.2|16|PROBE|...`), so you can read the virtual addresses and hop limit right in Wireshark.

## Known Limitations
* All processes run on one computer (localhost), real link capacity is not modeled.
* Loss/delay is applied by the sending process before `sendto`, so a dropped packet never shows up in Wireshark (only in the logs).
* Stop-and-wait has one message in flight, so throughput is at most one message per round trip.
* The ACK timeout is fixed at 0.5 s (no RTT estimation), and the retry limit is fixed at 5.