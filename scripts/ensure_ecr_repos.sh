#!/usr/bin/env bash
# Create the ECR repositories an enabled switch needs before the images are pushed.
# Usage: scripts/ensure_ecr_repos.sh <region> <image name>...      (run from the repository root)
# `make deploy` pushes images before Terraform runs, so a repository that a newly enabled flag
# adds (headway-train with enable_r3, headway-api with enable_r4) does not exist yet. For each
# image whose repository is missing this plans and applies only that repository and its lifecycle
# policy (a targeted plan, shown first) and aborts unless the plan creates nothing else and
# destroys nothing. The main plan, applied later by `make deploy`, shows the rest.
set -euo pipefail
region=$1
shift
tf_dir=${ECR_TF_DIR:-infra/main}

missing=()
for name in "$@"; do
  aws ecr describe-repositories --repository-names "headway-$name" --region "$region" >/dev/null 2>&1 \
    || missing+=("$name")
done
if [ ${#missing[@]} -eq 0 ]; then
  echo "ECR repositories exist for: $*"
  exit 0
fi
echo "missing ECR repositories: ${missing[*]}; creating them first (targeted plan)" >&2

targets=()
for name in "${missing[@]}"; do
  targets+=("-target=aws_ecr_repository.pipeline[\"$name\"]" "-target=aws_ecr_lifecycle_policy.pipeline[\"$name\"]")
done
cd "$tf_dir"
terraform plan -no-color -input=false -out=ecrplan "${targets[@]}" | tee ecrplan.txt
grep -Eq ' 0 to destroy' ecrplan.txt \
  || { echo "aborting: the ECR plan destroys resources (expected 0 to destroy)" >&2; exit 1; }
other=$(grep -E '^[[:space:]]*# .* will be (created|updated|destroyed|replaced)' ecrplan.txt \
  | grep -Ev 'aws_ecr_(repository|lifecycle_policy)\.pipeline\[' || true)
if [ -n "$other" ]; then
  echo "aborting: the ECR plan touches more than the repositories:" >&2
  echo "$other" >&2
  exit 1
fi
terraform apply -input=false ecrplan
