# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

Wiring only. The working agreement lives in `AGENTS.md`; do not duplicate it here.

@AGENTS.md

- Platform: Windows 11. Use Git Bash for `make` and POSIX scripts; `.claude/skills` is a native symlink to `../.agents/skills`.
- Azure CLI on the host (`winget install -e --id Microsoft.AzureCLI`) for `make az-login` only (PLAN-002 A7).
- Docker Desktop must be running: `make lint`, `make test` and `make format` run inside the dev image
  (`docker/dev.Dockerfile`, Python 3.11 + Java 11 + Terraform, matching Synapse Spark 3.5).
- Local stand-in for Snowflake: `make pg-up` starts Postgres on the Docker network `aml-net` (no host port);
  `make test` and `make demo-local` start it themselves. `make mssql-up` starts SQL Server 2022 as the stand-in
  for the Azure SQL source (CDC with SQL Agent); `make test` starts it too. Live Snowflake/Azure checks wait for the final window
  (`plan.md` A4, `docs/live-window.md`).
- Single test: `docker run --rm -v "$(pwd -W):/work" -w /work aml-risk-dev uv run --frozen pytest tests/test_repository.py::test_tracked_text_files_use_lf`
  (prefix with `MSYS_NO_PATHCONV=1` in Git Bash; run `make dev-image` first).
- Dependencies: edit `pyproject.toml`, then `uv lock`; the image installs from `uv.lock`.
