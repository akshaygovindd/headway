#!/usr/bin/env bash
# Pre-push check: `make check`, `make e2e` and the web job's static checks the way GitHub CI runs them.
#
# It clones the committed tree (HEAD) into a temporary directory and runs both there
# with a fresh environment (UV_PROJECT_ENVIRONMENT=.local/ci-venv, uv sync --frozen), so nothing
# that exists only on this machine can make it pass: uncommitted or ignored files, a stale venv or
# dbt_packages, the checkout's absolute path. Commit first; uncommitted changes are not tested.
#
#   scripts/prepush.sh              # make check, make e2e, make app-test, the web checks, tf-validate, secrets
#   scripts/prepush.sh check        # only one of them
#   scripts/prepush.sh e2e
#   scripts/prepush.sh app-test     # the Streamlit app tests (CI job app-test)
#   scripts/prepush.sh tf-validate  # terraform fmt and validate (CI job tf-validate; needs terraform)
#   scripts/prepush.sh secrets      # gitleaks over the clone's full history (CI job secrets; needs gitleaks)
#   scripts/prepush.sh web          # npm ci; lint, typecheck, contracts:check, fixtures:check,
#                                   # api-types:check, unit tests (not the Next build or Playwright)
#   ln -s ../../scripts/prepush.sh .git/hooks/pre-push   # run it on every push
set -euo pipefail

root="$(git rev-parse --show-toplevel)"
targets=("${@:-check e2e app-test web tf-validate secrets}")
# shellcheck disable=SC2206
targets=(${targets[@]})

if [ -n "$(git -C "$root" status --porcelain --untracked-files=no)" ]; then
  echo "prepush: uncommitted changes are not tested (only HEAD is); commit or stash them" >&2
fi

work="$(mktemp -d "${TMPDIR:-/tmp}/headway-prepush.XXXXXX")"
trap 'rm -rf "$work"' EXIT
git clone -q --no-hardlinks "$root" "$work/repo"   # a real clone: ruff and dbt honour .gitignore
cd "$work/repo"

export UV_PROJECT_ENVIRONMENT=.local/ci-venv
uv sync --frozen
for target in "${targets[@]}"; do
  if [ "$target" = check ]; then
    # Fixtures must be byte-identical whatever the host zone and the clock (CI is UTC; this Mac is not).
    echo "prepush: web fixtures under TZ=UTC / Pacific/Kiritimati at a fake now"
    TZ=UTC FAKE_NOW=1893456000 PYTHONPATH=scripts/faketime uv run python scripts/build_web_fixtures.py --check
    TZ=Pacific/Kiritimati FAKE_NOW=1600000000 PYTHONPATH=scripts/faketime uv run python scripts/build_web_fixtures.py --check
    echo "prepush: docs/DATA_DICTIONARY.md is current"
    uv run python scripts/build_data_dictionary.py --check
  fi
  if [ "$target" = web ]; then
    echo "prepush: web checks ($(git -C "$root" rev-parse --short HEAD), clean checkout)"
    (cd web && npm ci --no-audit --no-fund \
      && npm run lint && npm run typecheck \
      && npm run contracts:check && npm run fixtures:check && npm run api-types:check \
      && npm test)
    continue
  fi
  if [ "$target" = secrets ]; then
    command -v gitleaks >/dev/null || { echo "prepush: gitleaks is not installed (brew install gitleaks); CI runs this scan" >&2; exit 1; }
    echo "prepush: gitleaks over the full history ($(git -C "$root" rev-parse --short HEAD))"
    gitleaks git --no-banner --redact .
    continue
  fi
  if [ "$target" = tf-validate ]; then
    command -v terraform >/dev/null || { echo "prepush: terraform is not installed; CI runs make tf-validate" >&2; exit 1; }
    mkdir -p build && echo placeholder > build/ingest.zip   # validate only; the zip is not built here
    export TF_PLUGIN_CACHE_DIR="${TF_PLUGIN_CACHE_DIR:-$HOME/.terraform.d/plugin-cache}"
    mkdir -p "$TF_PLUGIN_CACHE_DIR"
  fi
  if [ "$target" = app-test ]; then
    uv sync --frozen --group app   # the app group is not in the default sync
  fi
  echo "prepush: make $target ($(git -C "$root" rev-parse --short HEAD), clean checkout)"
  make "$target"
done
echo "prepush: ok (${targets[*]})"
