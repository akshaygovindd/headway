#!/usr/bin/env bash
# Size the GitHub Actions training job on a realistic dataset: `python -m headway_ml.train_job` (the
# workflow's entry point) runs in the training image under a hard memory and CPU limit that stand for
# a hosted runner, against a local moto S3 seeded with synthetic closed days (smoke_train_seed.py).
# Reports peak cgroup and anonymous memory, duration, /tmp use, the OOM flag and the run record. No
# AWS access. The runner is x86_64 and this container arm64: memory is comparable, time is not exact.
#
#   train_job_proof.sh [days] [examples_per_day]      default 56 days, 90000 a day (about 5 million)
#   PROOF_MEMORY_MB  default 7168 (a private repository's standard runner; 16384 for a public one)
#   PROOF_CPUS       default 2     (4 for a public repository's standard runner)
#   PROOF_IMAGE      default headway-train:local
set -euo pipefail
days=${1:-56}
rows=${2:-90000}
root=$(cd "$(dirname "$0")/.." && pwd)
MEM_MB=${PROOF_MEMORY_MB:-7168}
CPUS=${PROOF_CPUS:-2}
IMAGE=${PROOF_IMAGE:-headway-train:local}
name="headway-train-job-proof-$$"
vol="$name-tmp"
moto_pid=
trap 'docker rm -f "$name" >/dev/null 2>&1 || true; docker volume rm "$vol" >/dev/null 2>&1 || true; [ -z "$moto_pid" ] || kill "$moto_pid" 2>/dev/null || true' EXIT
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

docker run -d --name "$name" --platform linux/arm64 --ipc=none \
    --memory="${MEM_MB}m" --memory-swap="${MEM_MB}m" --cpus="$CPUS" -v "$vol:/tmp" \
    --add-host=host.docker.internal:host-gateway \
    -e AWS_DEFAULT_REGION=us-east-1 -e AWS_ACCESS_KEY_ID=proof -e AWS_SECRET_ACCESS_KEY=proof \
    -e AWS_ENDPOINT_URL="http://host.docker.internal:$moto_port" -e RAW_BUCKET=proof \
    -e TRAIN_WINDOW_DAYS="$days" -e TRAIN_LOCK_STALE_MINUTES=90 -e HEADWAY_TRAIN_WORKDIR=/tmp \
    -e GITHUB_ACTIONS=true -e GITHUB_REPOSITORY=proof/proof -e GITHUB_RUN_ID=1 \
    --workdir /var/task --entrypoint /var/lang/bin/python3.12 "$IMAGE" -m headway_ml.train_job >/dev/null

anon_peak_file=$(mktemp); tmp_peak_file=$(mktemp); cg_peak_file=$(mktemp)
echo 0 >"$anon_peak_file"; echo 0 >"$tmp_peak_file"; echo 0 >"$cg_peak_file"
(
    while [ "$(docker inspect -f '{{.State.Running}}' "$name" 2>/dev/null)" = true ]; do
        read -r kb anon cg < <(docker exec "$name" sh -c \
            'echo "$(du -sk /tmp 2>/dev/null | cut -f1) $(awk "/^anon /{print \$2}" /sys/fs/cgroup/memory.stat) $(cat /sys/fs/cgroup/memory.peak)"' 2>/dev/null || echo "0 0 0")
        [ "${cg:-0}" -gt "$(cat "$cg_peak_file")" ] && echo "$cg" >"$cg_peak_file"
        [ "${kb:-0}" -gt "$(cat "$tmp_peak_file")" ] && echo "$kb" >"$tmp_peak_file"
        [ "${anon:-0}" -gt "$(cat "$anon_peak_file")" ] && echo "$anon" >"$anon_peak_file"
        sleep 0.5
    done
) 2>/dev/null &
sampler=$!

start=$(python3 -c 'import time; print(time.time())')
code=$(docker wait "$name")
end=$(python3 -c 'import time; print(time.time())')
oom=$(docker inspect "$name" --format '{{.State.OOMKilled}}')
wait "$sampler" 2>/dev/null || true
docker logs "$name" 2>&1 | tail -3 | cut -c1-600 >"$tmp_peak_file.log" || true
echo "days=$days examples_per_day=$rows memory_limit_mb=$MEM_MB cpus=$CPUS image=$IMAGE"
echo "peak_memory_mb_incl_page_cache=$(( $(cat "$cg_peak_file") / 1048576 )) (sampled every 0.5 s)"
echo "peak_anonymous_mb=$(( $(cat "$anon_peak_file") / 1048576 )) (sampled every 0.5 s)"
echo "duration_s=$(python3 -c "print(round($end - $start, 1))")"
echo "tmp_peak_mb=$(( $(cat "$tmp_peak_file") / 1024 ))"
echo "exit_code=$code oom_killed=$oom"
echo "run record / log tail:"; cat "$tmp_peak_file.log"
[ "$code" = 0 ] && [ "$oom" = false ]
