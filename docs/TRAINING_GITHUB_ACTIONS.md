# Weekly training on GitHub Actions (implemented 30 Nov, deployed 1 Dec)

**Status (3 Dec 2026):** deployed on 1 Dec; run 46704858038 succeeded (868,655 examples, baselines only), the Monday schedule first fires 7 Dec. The parts: `ml/headway_ml/train_job.py`,
`.github/workflows/train.yml`, `infra/main/train_actions.tf` (OIDC role), the run record
(`models/forecast/last_run.json`), the alarm `headway-train-job-failed` and the flag
`training_host`. The sizing below is settled by a measurement on synthetic data at the real volume
([MEASUREMENTS](MEASUREMENTS.md#training-on-a-github-actions-runner-measured-30-nov)): a 16 GB
runner fits a 56-day window (7.4 GB resident), a 7 GB runner does not. How to switch it on and back:
[DEPLOY](DEPLOY.md#training-on-github-actions-r3-deployed-1-dec-2026) and
[RUNBOOK](RUNBOOK.md#training-job). The rest of this page is the original plan, kept for the
reasoning; where it says "would", read "does".

Why: the training Lambda still cannot hold a real window. The account caps Lambda memory at 3008 MB
([ADR-024](ARCHITECTURE_DECISIONS.md#adr-024-account-lambda-memory-cap)). Training used about 10 KB
of resident memory per loaded example and was OOM-killed at 451 k examples; after the copy cuts of
2026-11-29 (item 1 below, done) it needs about 1.2 KB per example plus 0.5 GB and fits about 1.8
million. A real 56-day window is about 5 million examples, so **this fallback is still needed**
unless the window or the volume shrinks
([MEASUREMENTS](MEASUREMENTS.md#training-memory-under-the-3008-mb-account-cap-2026-11-28)). The model
is not shrunk and the per-day training cap is not lowered to make it fit: the job moves. R3 is off
in production, so nothing is failing; do not enable the Lambda schedule (`enable_r3`) with real data.

## Design

- **What runs:** the same code as the Lambda, `headway_ml.train_handler._train`, from the same
  repository commit, with the same inputs and outputs: it reads `state/forecast_examples` and
  `state/forecast_gate_days` from the raw bucket, writes `models/forecast/v<N>/` and
  `latest.json`, and keeps the MLflow database at `mlflow/` under the same lock object
  (`mlflow/train.lock`). Only the host changes. A small entry point (`python -m headway_ml.train_job`)
  would call `_train` with a boto3 client and a temp directory, as `lambda_handler` does.
- **Trigger:** `schedule: cron: "0 6 * * 1"` (Monday 06:00 UTC, as today) plus `workflow_dispatch`.
  GitHub may delay scheduled runs by several minutes; the job does not depend on the minute.
- **Credentials:** GitHub OIDC to an AWS role (`sts:AssumeRoleWithWebIdentity`, trust limited to
  this repository and the `main` branch), with the permissions of the existing train role in
  `infra/main/train.tf` (read `state/forecast_*`, read and write `mlflow/*` and `models/forecast/*`,
  nothing else). No long-lived keys in the repository.
- **Failure signal:** a failed workflow run notifies the repository owner; the existing
  `headway-train-errors` alarm no longer applies (it watches the Lambda), so both hosts write
  `models/forecast/last_run.json` (status, host, examples, duration, git sha, the run's URL, the
  error), the transform turns it into `TrainJobFailed` every hour (a failed last run, or none for
  9 days) and the alarm `headway-train-job-failed` watches that. The workflow's last step writes a
  failed record when the process was killed before it could. Missing a week is harmless: the next run takes the same data plus one more week.
- **Cost:** about 2 to 10 minutes of runner time a week. Data in: S3 to the runner, the closed-day
  parquet of 56 days (estimated tens to a few hundred MB: AWS data-transfer-out of a few cents a
  week). Terraform keeps the Lambda, its schedule and the alarm behind `enable_r3` so the
  pre-existing design stays reviewable; the Terraform change to drop them is separate.

## The sizing problem to settle first

A standard hosted runner has more memory than 3008 MB (7 GB or 16 GB depending on repository
visibility; check the repository's actual runner), but at the original 10 KB per example 16 GB held
about 1.6 million examples, short of 5 million. With the copies cut (about 1.2 KB per example plus
0.5 GB) 7 GB holds about 5 million on paper and 16 GB about 12 million, so a standard runner
should now fit a real window; size it by running `scripts/train_memory_proof.sh` at the real daily
volume. The options, none of which shrinks the model:

1. **Profile the 10 KB per example. Done (2026-11-29):** the input is 18 columns, about 150 bytes a row, so the
   resident size is mostly copies (pandas frames per fold, the bootstrap, the sampled frame). Cutting
   the copies (categoricals and float32 columns, loading each fold's frames lazily, freeing the
   backtest frame before the final fit) lowers memory without changing a single prediction. Done as
   described in [MEASUREMENTS](MEASUREMENTS.md#training-memory-under-the-3008-mb-account-cap-2026-11-28);
   `ml/tests/test_memory_equivalence.py` pins the outputs to a pre-change golden.
2. **A larger runner** (GitHub larger runners, billed per minute) or a self-hosted runner, if the
   profile leaves it above the standard runner.
3. **Load fewer rows only where the design already allows it:** training frames are capped per day
   by line and horizon (`TRAIN_MAX_ROWS_PER_DAY`); the cap can apply while loading instead of after
   it, which keeps the same training rows. Scoring still needs the full test week (about 0.7
   million examples).

Until one of these is done and measured on a realistic dataset (the proof script takes a window and
a rows-per-day figure; `PROOF_MEMORY_MB` and `PROOF_CPUS` set the limits), this write-up is a plan,
not a claim that the job fits.

## Rollout

1. ~~Profile and cut copies (item 1), prove equal metrics~~ done. ~~Size the runner at the real daily
   volume~~ done on synthetic data (`scripts/train_job_proof.sh`): 16 GB yes, 7 GB no.
2. ~~Add `train_job.py`, the OIDC role in Terraform and the workflow~~ done, not deployed. Still to
   do: run it once by hand (`workflow_dispatch`) and check `models/forecast/latest.json`, the run
   record and the MLflow run count (DEPLOY).
3. ~~Point the runbook's [Training job](RUNBOOK.md#training-job) at the workflow~~ done: one flag,
   `training_host`, picks the host and disables the Lambda's schedule when it is `github_actions`.
