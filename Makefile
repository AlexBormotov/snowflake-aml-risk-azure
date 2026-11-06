SHELL := bash

# Git Bash on Windows rewrites POSIX paths passed to docker; keep them as written.
export MSYS_NO_PATHCONV := 1

DEV_IMAGE := aml-risk-dev
# `pwd -W` gives a Windows path under Git Bash; plain `pwd` elsewhere.
HOST_DIR := $(shell pwd -W 2>/dev/null || pwd)

# Local Postgres stands in for Snowflake before the live window (plan.md A4). It publishes no host port and is
# reachable only from containers on NETWORK, so it runs without a password.
NETWORK := aml-net
PG_CONTAINER := aml-pg
PG_IMAGE := postgres:17.11-bookworm
# Local SQL Server stands in for the Azure SQL source (PLAN-002 D4). Same network, no host port; the sa password is
# generated once into the git-ignored .secrets/.
MSSQL_CONTAINER := aml-mssql
MSSQL_IMAGE := mcr.microsoft.com/mssql/server:2022-CU27-GDR1-ubuntu-22.04
MSSQL_PASSWORD_FILE := .secrets/mssql-sa

DOCKER_RUN := docker run --rm --network $(NETWORK) -e PGHOST=$(PG_CONTAINER) \
	-e MSSQL_HOST=$(MSSQL_CONTAINER) -e MSSQL_SA_PASSWORD_FILE=$(MSSQL_PASSWORD_FILE) \
	-e AZURE_CONFIG_DIR=/work/.secrets/azure \
	-e DBT_PROJECT_DIR=dbt -e DBT_PROFILES_DIR=dbt -v "$(HOST_DIR):/work" -w /work
IN_DEV := $(DOCKER_RUN) $(DEV_IMAGE)
# Same, with credentials from the git-ignored .env.
IN_DEV_ENV := $(DOCKER_RUN) --env-file .env $(DEV_IMAGE)

TF_SNOWFLAKE := terraform -chdir=infra/snowflake
TF_BOOTSTRAP := terraform -chdir=infra/bootstrap
TF_CHECK := terraform fmt -check -recursive infra \
	&& $(TF_SNOWFLAKE) init -backend=false -input=false >/dev/null && $(TF_SNOWFLAKE) validate \
	&& $(TF_BOOTSTRAP) init -backend=false -input=false >/dev/null && $(TF_BOOTSTRAP) validate
# Partial azurerm backend configuration for the other stacks, written by `make bootstrap`.
BACKEND_CONFIG := .secrets/backend.hcl

SCALE ?= small
SEED ?= 42
# Where load-dev and dbt-build run: postgres/local before the live window, snowflake/dev in it.
TARGET ?= postgres
DBT_TARGET ?= local

SILVER := data/silver/core_banking
DBT := uv run --frozen dbt

.PHONY: dev-image pg-up pg-down mssql-up mssql-down lint format test gen spark load-dev dbt-build demo-local reconcile \
	sf-ping sf-test az-login bootstrap bootstrap-test

dev-image:
	docker build -q -f docker/dev.Dockerfile -t $(DEV_IMAGE) . >/dev/null
	docker network inspect $(NETWORK) >/dev/null 2>&1 || docker network create $(NETWORK) >/dev/null

pg-up: dev-image
	docker start $(PG_CONTAINER) >/dev/null 2>&1 || docker run -d --name $(PG_CONTAINER) --network $(NETWORK) \
		-e POSTGRES_USER=aml -e POSTGRES_DB=aml -e POSTGRES_HOST_AUTH_METHOD=trust $(PG_IMAGE) >/dev/null
	until docker exec $(PG_CONTAINER) pg_isready -U aml -d aml >/dev/null 2>&1; do sleep 1; done

pg-down:
	docker rm -f $(PG_CONTAINER) >/dev/null 2>&1 || true

mssql-up: dev-image
	test -s $(MSSQL_PASSWORD_FILE) || (mkdir -p .secrets && printf 'A%s' "$$(openssl rand -hex 16)" > $(MSSQL_PASSWORD_FILE))
	docker start $(MSSQL_CONTAINER) >/dev/null 2>&1 || docker run -d --name $(MSSQL_CONTAINER) --network $(NETWORK) \
		-e ACCEPT_EULA=Y -e MSSQL_PID=Developer -e MSSQL_AGENT_ENABLED=true \
		-e MSSQL_SA_PASSWORD="$$(cat $(MSSQL_PASSWORD_FILE))" $(MSSQL_IMAGE) >/dev/null
	until docker exec $(MSSQL_CONTAINER) /opt/mssql-tools18/bin/sqlcmd -C -S localhost -U sa \
		-P "$$(cat $(MSSQL_PASSWORD_FILE))" -Q "select 1" >/dev/null 2>&1; do sleep 2; done

mssql-down:
	docker rm -f $(MSSQL_CONTAINER) >/dev/null 2>&1 || true

lint: dev-image
	$(IN_DEV) bash -c "uv run --frozen ruff check . && uv run --frozen ruff format --check . && $(TF_CHECK)"

format: dev-image
	$(IN_DEV) bash -c "uv run --frozen ruff format . && terraform fmt -recursive infra"

test: pg-up mssql-up
	$(IN_DEV) bash -c "uv run --frozen pytest \
		&& $(TF_BOOTSTRAP) init -backend=false -input=false >/dev/null && $(TF_BOOTSTRAP) test"

gen: dev-image
	$(IN_DEV) uv run --frozen python -m generator --scale $(SCALE) --seed $(SEED) --out data/generated

spark: dev-image
	$(IN_DEV) uv run --frozen python -m spark_jobs.bronze_to_silver --local \
		--bronze data/generated/bronze/core_banking --silver $(SILVER)

ifeq ($(TARGET),snowflake)
load-dev: dev-image
	$(IN_DEV_ENV) uv run --frozen python -m loader.load_dev --target snowflake --silver $(SILVER)
else
load-dev: pg-up
	$(IN_DEV) uv run --frozen python -m loader.load_dev --target postgres --silver $(SILVER)
endif

ifeq ($(DBT_TARGET),local)
dbt-build: pg-up
	$(IN_DEV) bash -c "$(DBT) deps --quiet && $(DBT) build --target local"
else
dbt-build: dev-image
	$(IN_DEV_ENV) bash -c "$(DBT) deps --quiet && $(DBT) build --target $(DBT_TARGET)"
endif

# Whole slice without Azure: generate, then per CDC batch merge silver, load RAW and build vault and mart
# (Postgres by default; DBT_TARGET=dev replays into Snowflake in the live window).
demo-local: pg-up
	$(if $(filter local,$(DBT_TARGET)),$(IN_DEV),$(IN_DEV_ENV)) bash -c "uv run --frozen python -m generator --scale $(SCALE) --seed $(SEED) --out data/generated \
		&& uv run --frozen python -m scripts.replay_local --generated data/generated --silver $(SILVER) --target $(DBT_TARGET)"

# Source -> silver -> mart totals per business date into AUDIT.RECONCILIATION; non-zero exit names the layer.
RECONCILE := uv run --frozen python -m reconcile.reconcile --silver $(SILVER) \
	--control data/generated/control/control_totals.parquet
ifeq ($(TARGET),snowflake)
reconcile: dev-image
	$(IN_DEV_ENV) $(RECONCILE) --target snowflake
else
reconcile: pg-up
	$(IN_DEV) $(RECONCILE) --target postgres
endif

sf-ping: dev-image
	$(IN_DEV_ENV) uv run --frozen python scripts/sf_ping.py

# Azure sign-in for the dev container; the token cache stays in the git-ignored .secrets/azure (PLAN-002 D7).
az-login: dev-image
	$(IN_DEV_ENV) az login --use-device-code

# Live: persistent Azure resources (state storage, auto-destroy, budget, source database), then the backend config
# the other stacks init with.
bootstrap: dev-image
	$(IN_DEV_ENV) bash -c "$(TF_BOOTSTRAP) init -input=false && $(TF_BOOTSTRAP) apply -input=false -auto-approve \
		&& $(TF_BOOTSTRAP) output -raw backend_config > $(BACKEND_CONFIG)"

# Live: an expired session group is deleted by the workflow, an untagged one survives, the budget is $12.
bootstrap-test: dev-image
	$(IN_DEV_ENV) scripts/bootstrap-test.sh

# Live (A4 final window): apply the Snowflake module as the admin user, then check roles and policies.
sf-test: dev-image
	$(IN_DEV_ENV) scripts/sf-test.sh
