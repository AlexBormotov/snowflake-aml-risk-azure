SHELL := bash

# Git Bash on Windows rewrites POSIX paths passed to docker; keep them as written.
export MSYS_NO_PATHCONV := 1

DEV_IMAGE := aml-risk-dev
# `pwd -W` gives a Windows path under Git Bash; plain `pwd` elsewhere.
HOST_DIR := $(shell pwd -W 2>/dev/null || pwd)
IN_DEV := docker run --rm -v "$(HOST_DIR):/work" -w /work $(DEV_IMAGE)
# Same, with credentials from the git-ignored .env.
IN_DEV_ENV := docker run --rm --env-file .env -v "$(HOST_DIR):/work" -w /work $(DEV_IMAGE)

SCALE ?= small
SEED ?= 42

.PHONY: dev-image lint format test gen spark sf-ping

dev-image:
	docker build -q -f docker/dev.Dockerfile -t $(DEV_IMAGE) . >/dev/null

lint: dev-image
	$(IN_DEV) bash -c "uv run --frozen ruff check . && uv run --frozen ruff format --check ."

format: dev-image
	$(IN_DEV) uv run --frozen ruff format .

test: dev-image
	$(IN_DEV) uv run --frozen pytest

gen: dev-image
	$(IN_DEV) uv run --frozen python -m generator --scale $(SCALE) --seed $(SEED) --out data/generated

spark: dev-image
	$(IN_DEV) uv run --frozen python -m spark_jobs.bronze_to_silver --local \
		--bronze data/generated/bronze/core_banking --silver data/silver/core_banking

sf-ping: dev-image
	$(IN_DEV_ENV) uv run --frozen python scripts/sf_ping.py
