#!/usr/bin/env bash
# Prove the training image fits the account's Lambda memory cap (3008 MB, ADR-024) on a realistic
# dataset: the handler runs under docker --memory=3008m (swap off), a 1 GiB /tmp like the function's
# ephemeral storage, read-only root, unprivileged user, against a local moto S3 seeded with
# synthetic closed days (scripts/smoke_train_seed.py). Reports peak cgroup memory, duration, /tmp
# high-water mark, OOM flag and the handler's result. No AWS access.
#
#   train_memory_proof.sh [days] [rows_per_day]     default 56 days, about 8000 rows a day
set -euo pipefail
days=${1:-56}
rows=${2:-8000}
root=$(cd "$(dirname "$0")/.." && pwd)
MEM_MB=3008
name="headway-train-proof-$$"
moto_pid=
trap 'docker rm -f "$name" >/dev/null 2>&1 || true; [ -z "$moto_pid" ] || kill "$moto_pid" 2>/dev/null || true' EXIT
free_port() { python3 -c 'import socket; s = socket.socket(); s.bind(("", 0)); print(s.getsockname()[1])'; }

py=$(cd "$root" && uv run python -c 'import sys; print(sys.executable)')
moto_port=$(free_port)
"$py" -m moto.server -H 0.0.0.0 -p "$moto_port" >/dev/null 2>&1 &
moto_pid=$!
for _ in $(seq 1 40); do curl -s -o /dev/null --max-time 2 "localhost:$moto_port/" && break; sleep 0.5; done

rep=$(( (rows + 383) / 384 ))  # the synthetic generator makes 384 examples a day
(cd "$root" && uv run --project ml python scripts/smoke_train_seed.py \
    --endpoint "http://localhost:$moto_port" --bucket proof --gate-days 21 \
    --weeks $(( days / 7 )) --rep "$rep")

port=$(free_port)
docker run -d --name "$name" --platform linux/arm64 --read-only --ipc=none \
    --memory="${MEM_MB}m" --memory-swap="${MEM_MB}m" --tmpfs /tmp:exec,size=1024m \
    --user 993:990 -p "$port:8080" --add-host=host.docker.internal:host-gateway \
    -e AWS_DEFAULT_REGION=us-east-1 -e AWS_ACCESS_KEY_ID=proof -e AWS_SECRET_ACCESS_KEY=proof \
    -e AWS_ENDPOINT_URL="http://host.docker.internal:$moto_port" -e RAW_BUCKET=proof \
    -e AWS_LAMBDA_FUNCTION_MEMORY_SIZE="$MEM_MB" \
    --entrypoint env headway-train:local -u HOME /lambda-entrypoint.sh \
    headway_ml.train_handler.lambda_handler >/dev/null
for _ in $(seq 1 60); do curl -s -o /dev/null --max-time 2 "localhost:$port/" && break; sleep 0.5; done

# Sample /tmp use while the invocation runs.
tmp_peak_file=$(mktemp)
echo 0 >"$tmp_peak_file"
(
    while docker inspect "$name" >/dev/null 2>&1; do
        kb=$(docker exec "$name" sh -c 'du -sk /tmp 2>/dev/null | cut -f1' 2>/dev/null || echo 0)
        [ "${kb:-0}" -gt "$(cat "$tmp_peak_file")" ] && echo "$kb" >"$tmp_peak_file"
        sleep 1
    done
) &
sampler=$!

start=$(python3 -c 'import time; print(time.time())')
out=$(curl -s --max-time 900 -XPOST "localhost:$port/2015-03-31/functions/function/invocations" -d '{}')
end=$(python3 -c 'import time; print(time.time())')
peak=$(docker exec "$name" cat /sys/fs/cgroup/memory.peak 2>/dev/null || echo "")
oom=$(docker inspect "$name" --format '{{.State.OOMKilled}}')
status=$(docker inspect "$name" --format '{{.State.Status}}')
kill "$sampler" 2>/dev/null || true
echo "days=$days rows_per_day=$rows memory_limit_mb=$MEM_MB"
[ -n "$peak" ] && echo "peak_memory_mb=$(( peak / 1048576 ))" || echo "peak_memory_mb=unavailable"
echo "duration_s=$(python3 -c "print(round($end - $start, 1))")"
echo "tmp_peak_mb=$(( $(cat "$tmp_peak_file") / 1024 ))"
echo "oom_killed=$oom container_status=$status"
SMOKE_OUT="$out" python3 -c "
import json, os
r = json.loads(os.environ['SMOKE_OUT'])
print('result:', {k: r.get(k) for k in ('status', 'examples', 'model_version', 'gate_passed_lines', 'duration_ms', 'errorMessage')})
raise SystemExit(0 if r.get('status') == 'trained' else 1)"
