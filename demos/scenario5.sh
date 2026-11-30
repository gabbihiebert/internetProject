#!/usr/bin/env bash
# §6.1 scenario 5 evidence: one forced drop (PROBE:0 at H1) + one delayed link (A->B 300ms).
set -euo pipefail
CFG=topology_scenario5.json
RUN=scenario5-$(date +%s)
mkdir -p runs/$RUN
LOG=runs/$RUN

python host.py   --config $CFG --name H1 --mode echo           2>&1 | tee $LOG/H1.log &
python router.py --config $CFG --name A  --seed 1              2>&1 | tee $LOG/A.log  &
python router.py --config $CFG --name B  --seed 2              2>&1 | tee $LOG/B.log  &
python router.py --config $CFG --name C  --seed 3              2>&1 | tee $LOG/C.log  &
python router.py --config $CFG --name D  --seed 4              2>&1 | tee $LOG/D.log  &
python host.py   --config $CFG --name H2 --mode echo           2>&1 | tee $LOG/H2.log &
sleep 1

python host.py --config $CFG --name H1 --mode probe \
    --dst 10.0.0.2 --count 3 --interval 0.5 --timeout 1.0 \
    --drop-once PROBE:0 2>&1 | tee $LOG/initiator.log

sleep 1
kill %1 %2 %3 %4 %5 %6 2>/dev/null || true
wait 2>/dev/null || true

echo "--- forced drop ---"
grep 'reason=drop_once' $LOG/*.log || true
echo "--- timeout for the dropped probe ---"
grep 'event=TIMEOUT msg_id=.*reason=no_echo' $LOG/*.log || true
echo "--- delayed sends/flushes ---"
grep -E 'delayed_ms=|event=SEND_FLUSH' $LOG/*.log || true