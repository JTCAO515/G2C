#!/bin/sh
# perf/matrix.sh <label> <users> [loadgen args...]
# One isolated run: fresh stack (volumes dropped, 256 users re-provisioned), sampler + loadgen, results in perf/out/.
# Never touches Hong Kong; fakes are local. Knobs: RIG_POOL, RIG_WORKERS, RIG_EXTRA (space-separated NAME=value), RIG_*_CPUS.
set -e
HERE="$(cd "$(dirname "$0")" && pwd)"; ROOT="$(cd "$HERE/.." && pwd)"
label="$1"; users="$2"; shift 2
dur=${RIG_DUR:-120}; warm=${RIG_WARM:-20}
cd "$ROOT"
. scripts/env.sh
extra=""; for kv in $RIG_EXTRA; do extra="$extra --extra-env $kv"; done
.venv/bin/python perf/rig/prepare.py --users 256 ${RIG_POOL:+--db-pool $RIG_POOL} ${RIG_WORKERS:+--worker-concurrency $RIG_WORKERS} $extra
sh perf/run.sh down >/dev/null 2>&1 || true
sh perf/run.sh up -d postgres >/dev/null 2>&1
sleep 12
sh perf/run.sh up provision 2>&1 | grep -E "PROVISION_PASS|Error" || true
sh perf/run.sh start >/dev/null 2>&1
mkdir -p "$HERE/out"
python3 "$HERE/sample.py" "$HERE/out/$label.samples.jsonl" --seconds $((dur + warm + 20)) >/dev/null 2>&1 &
sampler=$!
sh perf/run.sh load --users "$users" --duration $dur --warmup $warm --label "$label" "$@" 2>&1 | grep -v Container || true
wait $sampler 2>/dev/null || true
