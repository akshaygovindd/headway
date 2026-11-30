#!/usr/bin/env bash
# Fail unless the deployed ingest function runs the zip that was just built.
# Usage: scripts/verify_ingest_code.sh <zip> <function name> <region>
# Lambda's CodeSha256 is the base64 SHA-256 of the zip, so it is compared with the file's own. The
# image functions are checked by their tags (set_image_tags.sh); the ingest function is a zip and
# had no check, so `make deploy` once left it on code from before the spacing guard (INCIDENTS).
set -euo pipefail
zip=$1 name=$2 region=$3
test -f "$zip" || { echo "$zip not found: run make lambda-zip" >&2; exit 1; }
built=$(openssl dgst -sha256 -binary "$zip" | openssl base64 -A)
deployed=$(aws lambda get-function-configuration --function-name "$name" --region "$region" \
  --query CodeSha256 --output text)
if [ "$built" != "$deployed" ]; then
  echo "$name runs code ($deployed) that is not $zip ($built); the zip was not deployed" >&2
  exit 1
fi
echo "$name runs $zip ($built)"
