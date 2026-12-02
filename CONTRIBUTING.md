# Contributing

## Before you push

```sh
scripts/prepush.sh        # make check, make e2e, then the web checks (or: make prepush)
scripts/prepush.sh web    # one of them (check, e2e, web)
ln -s ../../scripts/prepush.sh .git/hooks/pre-push   # optional: run it on every push
```

It tests the committed tree (a fresh clone of HEAD) in a temporary directory with a fresh environment
(`UV_PROJECT_ENVIRONMENT=.local/ci-venv uv sync --frozen`), the way `.github/workflows/ci.yml`
does. Commit first; uncommitted changes are not tested. Running `make check` in your working copy
is not enough: it passes on files and paths that exist only on your machine. CI was red for three
pushes (27 Nov 2026) because a fixture held the writer's absolute path and the e2e expected
tables were not regenerated after a dbt change; both passed or were never run locally.

The `web` target runs `npm ci` in the clone, then lint, typecheck, `contracts:check`,
`fixtures:check`, `api-types:check` and the unit tests. CI failed on a stale `web/src/data/contracts.json`
(28 Nov 2026) after a dbt column description changed; after changing a dbt model or the API, run
`cd web && npm run contracts && npm run fixtures && npm run api-types` and commit the result.

The `tf-validate` target runs `terraform fmt -check` and `validate` (a placeholder Lambda zip stands in) and the
`secrets` target runs gitleaks over the clone's full history; both fail, not skip, when the tool is missing.

Also run the part of CI that `prepush.sh` leaves out when you touch it: the
web build and Playwright tests, `cd web && npm run build:mock && npm run test:e2e` (with
`set -o pipefail` in your shell if you pipe their output).

## Changing a dbt model

`make e2e` compares marts with `tests/e2e/expected/`. When a change moves them, update with
`uv run --project dbt python scripts/e2e.py --update` only after you can explain every changed
column, and say so in the commit message.
