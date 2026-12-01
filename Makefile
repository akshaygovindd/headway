# Packages provided by the Lambda Python runtime; excluded from the zip.
LAMBDA_EXCLUDE := boto3 botocore s3transfer jmespath python-dateutil six urllib3 pyarrow

.PHONY: rollback-gold data-dictionary ops-log ecr-repos prepush images-list push-images-list api-dev web-dev api-smoke ml-test backtest dbt-deps slo-report demo-r2 acceptance acceptance-r2 validate check lambda-zip tf-validate dbt e2e app-test demo-data demo images-build images-push transform-smoke transform-smoke-r4 curate-smoke train-smoke ingest-smoke images-smoke deploy seed evals alert-classifier acceptance-r3 alert-handcheck

DEMO_DIR := .local/demo
DEMO_DATA_URL := file://$(abspath $(DEMO_DIR))/public/boston

# Install the pinned dbt packages (Elementary, dbt_utils) when dbt/headway/dbt_packages is missing.
dbt-deps:
	uv run python scripts/dbt_deps.py

# Before pushing: make check, make e2e and the web checks in a clean checkout of HEAD, as CI runs them.
prepush:
	scripts/prepush.sh

check: dbt-deps
	uv run ruff check .
	uv run ruff format --check .
	uv run mypy src dbt/headway_transform evals
	uv run pytest
	$(MAKE) ml-test

# Analyst evals (docs/EVALS.md): 40 questions over the frozen snapshot in evals/snapshot/, scored
# against SQL gold answers; exits non-zero when a threshold fails. Needs OPENAI_API_KEY (real model,
# cost printed and capped by --max-cost); `make evals EVALS_ARGS=--fake` runs the scripted model.
EVALS_ARGS ?=
evals:
	uv run python -m evals.run $(EVALS_ARGS)

# Forecast evaluation (ml/ has its own environment; `uv run --project ml` syncs it from ml/uv.lock,
# so a clean clone needs nothing else).
ml-test:
	cd ml && uv run mypy headway_ml tests
	cd ml && uv run pytest -q

# Backtest the forecast baselines on a DuckDB built with HEADWAY_ENABLE_R3=true (default: the
# demo-r2 build). Results: .local/backtest/backtest.duckdb (agg_forecast_backtest), MLflow
# .local/mlflow. Pass BACKTEST_ARGS="--db ... --out ...".
BACKTEST_ARGS ?=
backtest:
	HEADWAY_ENABLE_R3=true PYTHONPATH=ml uv run --project ml python -m headway_ml.backtest $(BACKTEST_ARGS)

# Alert classifier pilot (docs/ALERT_CLASSIFIER.md): needs every row of evals/alert_labels.csv labelled;
# the LLM model runs only with OPENAI_API_KEY set. Pass ALERT_ARGS="--labels ... --out ...".
ALERT_ARGS ?=
alert-classifier:
	cd ml && uv run python -m headway_ml.alert_classifier $(ALERT_ARGS)

lambda-zip:
	rm -rf build/lambda build/ingest.zip build/requirements.txt
	mkdir -p build/lambda
	uv export --frozen --no-dev --no-hashes --no-emit-project \
		$(foreach p,$(LAMBDA_EXCLUDE),--no-emit-package $(p)) > build/requirements.txt
	uv pip install --quiet --target build/lambda --python-platform aarch64-manylinux2014 \
		--python-version 3.12 --only-binary :all: -r build/requirements.txt
	cp -R src/headway build/lambda/headway
	cp -R config build/lambda/config
	uv run python scripts/make_zip.py build/lambda build/ingest.zip
	@ls -l build/ingest.zip

tf-validate:
	terraform fmt -check -recursive infra
	cd infra/bootstrap && terraform init -backend=false -input=false >/dev/null && terraform validate
	cd infra/main && terraform init -backend=false -input=false >/dev/null && terraform validate

# Build the dbt project against .local/replay (populate it first with
# `uv run headway replay --source samples/boston --target .local/replay --city boston`).
dbt: dbt-deps
	mkdir -p .local
	uv run --project dbt dbt build --project-dir dbt/headway --profiles-dir dbt/headway --target local
	uv run --project dbt python scripts/check_dbt_docs.py

# Replay samples/boston into a temp dir, build dbt against it and compare key tables.
e2e: dbt-deps
	uv run --project dbt python scripts/e2e.py

# Release 1 acceptance report (PASS/FAIL/MANUAL per A1-A12) from the repo, the public gold and
# read-only AWS; also refreshes the latency and cost rows of docs/MEASUREMENTS.md.
acceptance:
	uv run python scripts/acceptance.py

# Release 2 acceptance report (PASS/FAIL/MANUAL per B1-B12, then additional operational checks);
# read-only, writes nothing.
acceptance-r2:
	uv run python scripts/acceptance_r2.py

# Release 3 acceptance report (PASS/FAIL/MANUAL per C1-C13, then additional production-soak checks);
# read-only, writes nothing.
acceptance-r3:
	uv run python scripts/acceptance_r3.py

# C13 hand-check sheet: 10 matched incidents, 10 unmatched incidents and 10 unmatched alerts with
# their evidence, for a person to fill (docs/MEASUREMENTS.md, "Alert vs reality"). HANDCHECK_DB is
# a dbt DuckDB built with HEADWAY_ENABLE_R3=true.
HANDCHECK_DB ?= .local/demo-r2/headway.duckdb
HANDCHECK_OUT ?= .local/alert_handcheck.csv
alert-handcheck:
	uv run python scripts/alert_handcheck.py --db $(HANDCHECK_DB) --out $(HANDCHECK_OUT) \
		--per-kind 10 --kinds incident/matched,incident/unmatched_incident,alert/unmatched_alert

# Cross-check reconstructed arrivals against MBTA LAMP (downloads to .local/validation; needs a
# built .local/prod_test.duckdb, see docs/VALIDATION.md). Not part of `make check`.
validate:
	uv run python scripts/validate_reconstruction.py

# Streamlit app tests (own dependency group; not part of `make check`).
app-test: dbt-deps
	uv run --group app pytest app/tests -q

# Replay the sample, build dbt, export gold and write the live snapshot into .local/demo.
demo-data:
	uv run python scripts/build_demo.py $(DEMO_DIR)

# Build the demo data and launch the app on it.
demo: demo-data
	HEADWAY_DATA_URL=$(DEMO_DATA_URL) uv run --group app streamlit run app/Home.py

# Write docs/SLO_REPORT.md from the published SLO tables over HTTPS (HEADWAY_DATA_URL, else the
# public bucket); no credentials.
# Point gold back at the previous good release (docs/RUNBOOK.md, Gold releases). Needs
# HEADWAY_PUBLIC_BUCKET and AWS credentials; RELEASE=<run_id> names a specific release.
rollback-gold:
	uv run python -m headway.release rollback $(if $(RELEASE),--to $(RELEASE))

# docs/DATA_DICTIONARY.md from the dbt project, the export lists and the curation schemas
# (`make prepush` fails when it is stale).
data-dictionary:
	uv run python scripts/build_data_dictionary.py

# docs/OPERATIONS.md from published data; RUNS=<copy of state/transform_runs> adds the private run records.
ops-log:
	uv run python scripts/ops_log.py $(if $(RUNS),--runs $(RUNS))

slo-report:
	uv run python scripts/slo_report.py

# Release 2 demo on the real 27 h spike capture (.local/spike_root): builds every model with
# HEADWAY_ENABLE_R2=true, exports gold to .local/demo-r2 and launches the app on it.
demo-r2:
	uv run python scripts/demo_r2.py

# Container images for the curate/static and transform Lambdas (linux/arm64).
IMAGE_TAG ?= $(shell git rev-parse --short HEAD)
AWS_REGION ?= us-east-1
TFVARS := infra/main/terraform.tfvars
# ENABLE_R3 / ENABLE_R4 default to enable_r3 / enable_r4 in terraform.tfvars (false when unset), so
# the train and api images, and their ECR repositories, are only used when Terraform creates them.
tfvar_flag = $(shell sed -nE 's/^[[:space:]]*$(1)[[:space:]]*=[[:space:]]*(true|false)([[:space:]]*\#.*)?[[:space:]]*$$/\1/p' $(TFVARS) 2>/dev/null | tail -n 1)
ENABLE_R3 ?= $(call tfvar_flag,enable_r3)
ENABLE_R4 ?= $(call tfvar_flag,enable_r4)
# Smoke tests and `make images-build` always cover every image. Only what is pushed is filtered.
IMAGES := curate transform train api
PUSH_IMAGES := $(strip curate transform $(if $(filter true,$(ENABLE_R3)),train) $(if $(filter true,$(ENABLE_R4)),api))
# images-build builds BUILD_IMAGES: everything by default, only what is pushed for push and deploy.
BUILD_IMAGES = $(IMAGES)
images-push deploy: BUILD_IMAGES = $(PUSH_IMAGES)

# Prints the smoke/build list and the push list (tests/unit/test_makefile_images.py runs it).
images-list:
	@echo "$(IMAGES)"

push-images-list:
	@echo "$(PUSH_IMAGES)"

images-build:
	@set -e; for name in $(BUILD_IMAGES); do \
		args=; if [ $$name = train ] || [ $$name = transform ]; then args="--build-arg GIT_SHA=$(IMAGE_TAG)"; fi; \
		docker buildx build --platform linux/arm64 --provenance=false --sbom=false --load -f docker/$$name.Dockerfile \
			$$args -t headway-$$name:$(IMAGE_TAG) -t headway-$$name:local .; \
	done
	@for name in $(BUILD_IMAGES); do \
		docker image inspect headway-$$name:local --format "headway-$$name:$(IMAGE_TAG) {{.Size}}" \
			| awk '{printf "%s  %.0f MB\n", $$1, $$2 / 1000000}'; \
	done

# Lambda-conditions smoke tests (docker + the images from `make images-build`): Runtime Interface
# Emulator, read-only root, writable /tmp only, unprivileged user, HOME unset, local fixtures.
transform-smoke:
	scripts/smoke_image.sh transform

# Same image with HEADWAY_ENABLE_R2=true and HEADWAY_ENABLE_R4=true: the r4 models build and export.
transform-smoke-r4:
	scripts/smoke_image.sh transform-r4

curate-smoke:
	scripts/smoke_image.sh curate

train-smoke:
	scripts/smoke_image.sh train

# Ingest is a zip function: this runs the built package on the Lambda Python image at 128 MB.
ingest-smoke: lambda-zip
	scripts/smoke_image.sh ingest

api-smoke:
	scripts/smoke_image.sh api

# Public site (web/, docs: web/README.md). `make api-dev` serves the metric API on :8000 from the
# demo gold (`make demo-data` builds it); `make web-dev` runs Next.js on :3000 against it.
api-dev:
	@test -d $(DEMO_DIR)/public/boston/gold || { echo "no demo gold: run 'make demo-data' first" >&2; exit 1; }
	HEADWAY_DATA_URL=$(DEMO_DATA_URL) API_CORS_ORIGINS=http://localhost:3000 \
		uv run uvicorn headway_api.app:create_app --factory --port 8000

web-dev:
	cd web && { test -d node_modules || npm ci; } && HEADWAY_API_URL=http://localhost:8000 npm run dev

images-smoke: curate-smoke transform-smoke transform-smoke-r4 train-smoke api-smoke ingest-smoke

# Logs in to ECR, tags with the git short sha and pushes. The ECR repositories must already exist
# (`make deploy` creates a missing one first: `make ecr-repos`). Prints the image URIs to put in terraform.tfvars.
images-push: images-build
	@set -eo pipefail; \
	account=$$(aws sts get-caller-identity --query Account --output text); \
	registry=$$account.dkr.ecr.$(AWS_REGION).amazonaws.com; \
	aws ecr get-login-password --region $(AWS_REGION) \
		| docker login --username AWS --password-stdin $$registry; \
	for name in $(PUSH_IMAGES); do \
		docker tag headway-$$name:$(IMAGE_TAG) $$registry/headway-$$name:$(IMAGE_TAG); \
		docker push $$registry/headway-$$name:$(IMAGE_TAG); \
	done; \
	echo; \
	echo "curate_image_uri    = \"$$registry/headway-curate:$(IMAGE_TAG)\""; \
	echo "transform_image_uri = \"$$registry/headway-transform:$(IMAGE_TAG)\""; \
	if [ "$(ENABLE_R3)" = true ]; then \
		echo "train_image_uri     = \"$$registry/headway-train:$(IMAGE_TAG)\"  # only with enable_r3"; \
	fi; \
	if [ "$(ENABLE_R4)" = true ]; then \
		echo "api_image_uri       = \"$$registry/headway-api:$(IMAGE_TAG)\"  # only with enable_r4"; \
	fi

# Create the ECR repositories a newly enabled switch needs (headway-train, headway-api): a targeted
# plan of only those repositories and their lifecycle policies, shown and applied, before any push.
ecr-repos:
	scripts/ensure_ecr_repos.sh $(AWS_REGION) $(PUSH_IMAGES)

# Rebuild the ingest zip, create any missing ECR repository for an enabled switch, push the images,
# point terraform.tfvars at the new git short sha (curate, transform, and train and api when their
# switches are on; scripts/set_image_tags.sh adds a line for an image that has none yet and aborts
# if one did not take), plan and apply. Aborts before the apply unless the plan destroys nothing.
# Needs AWS credentials.

deploy: lambda-zip ecr-repos images-push
	@set -eo pipefail; \
	test -f $(TFVARS) || { echo "$(TFVARS) not found" >&2; exit 1; }; \
	registry=$$(aws sts get-caller-identity --query Account --output text).dkr.ecr.$(AWS_REGION).amazonaws.com; \
	scripts/set_image_tags.sh $(TFVARS) $(IMAGE_TAG) $(if $(filter true,$(ENABLE_R3)),true,false) $(if $(filter true,$(ENABLE_R4)),true,false) $$registry; \
	cd infra/main; \
	terraform plan -no-color -input=false -out=tfplan | tee tfplan.txt; \
	if grep -q '^No changes' tfplan.txt; then echo "nothing to apply"; else \
		grep -Eq '[0-9]+ to destroy' tfplan.txt && grep -Eq ' 0 to destroy' tfplan.txt \
			|| { echo "aborting: the plan destroys resources (expected 0 to destroy)" >&2; exit 1; }; \
		terraform apply -input=false tfplan; \
	fi; \
	cd ../..; scripts/verify_ingest_code.sh build/ingest.zip headway-ingest-rt $(AWS_REGION)

# Seed the pipeline in order: static GTFS, manifests backfill, curate, transform. Prints each result
# and stops at the first function error.
seed:
	@set -eo pipefail; \
	invoke() { \
		name=$$1; payload=$$2; timeout=$$3; out=$$(mktemp); \
		echo "== $$name $$payload"; \
		err=$$(aws lambda invoke --region $(AWS_REGION) --function-name $$name --cli-read-timeout $$timeout \
			--cli-binary-format raw-in-base64-out --payload "$$payload" \
			--query FunctionError --output text $$out); \
		cat $$out; echo; rm -f $$out; \
		[ "$$err" = "None" ] || { echo "$$name failed: $$err" >&2; exit 1; }; \
	}; \
	invoke headway-static '{}' 330; \
	invoke headway-curate '{"task":"backfill_manifests"}' 330; \
	invoke headway-curate '{}' 330; \
	invoke headway-transform '{}' 930
