#!/usr/bin/env bash
# Point the image URIs in a terraform.tfvars at one tag, then check the result.
# Usage: scripts/set_image_tags.sh <tfvars> <tag> <enable_r3: true|false> <enable_r4: true|false> [registry]
# curate and transform always; train when R3 is on; api when R4 is on. An image that is in use and
# has no `<name>_image_uri` line yet (a switch turned on for the first time) gets one, in the
# registry given or the one of an existing line. Fails, naming the images, when any image that is in
# use did not end up on the tag (no registry to add a line in, or a line in another repository).
set -euo pipefail
file=$1 tag=$2 r3=${3:-false} r4=${4:-false} registry=${5:-}
test -f "$file" || { echo "$file not found" >&2; exit 1; }

wanted=(curate transform)
[ "$r3" = true ] && wanted+=(train)
[ "$r4" = true ] && wanted+=(api)

if [ -z "$registry" ]; then  # the registry of any image line already in the file
  registry=$(sed -nE 's|^[[:space:]]*[a-z]+_image_uri[[:space:]]*=[[:space:]]*"([^"/]*)/headway-[a-z]+:[^"]*".*|\1|p' "$file" | head -n 1)
fi
for name in "${wanted[@]}"; do
  grep -Eq "^[[:space:]]*${name}_image_uri[[:space:]]*=" "$file" && continue
  [ -n "$registry" ] || continue  # nowhere to take the registry from: the check below names the image
  [ -z "$(tail -c1 "$file")" ] || echo >>"$file"  # the file may not end with a newline
  printf '%s_image_uri = "%s/headway-%s:%s"\n' "$name" "$registry" "$name" "$tag" >>"$file"
  echo "added ${name}_image_uri to ${file}" >&2
done

for name in curate transform train api; do
  sed -i.bak -E "s|^(${name}_image_uri[[:space:]]*=[[:space:]]*\"[^\"]*headway-${name}:)[^\"]*\"|\1${tag}\"|" "$file"
done
rm -f "$file.bak"

missing=()
for name in "${wanted[@]}"; do
  grep -Eq "^[[:space:]]*${name}_image_uri[[:space:]]*=[[:space:]]*\"[^\"]*headway-${name}:${tag}\"" "$file" || missing+=("$name")
done
if [ ${#missing[@]} -gt 0 ]; then
  echo "could not set the image tag to ${tag} in ${file} for: ${missing[*]}" >&2
  exit 1
fi
