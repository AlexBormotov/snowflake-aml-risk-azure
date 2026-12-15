---
id: PLAN-002
title: Azure phase of SPEC-001 (WU-09 to WU-14)
spec: SPEC-001
research: docs/research/2026-11-06-azure-slice.md
owner: repository owner
status: approved by owner on 2026-11-06, D1-D7 as recommended
---

# PLAN-002: Azure phase of SPEC-001 (WU-09 to WU-14)

`plan.md` (PLAN-001) deferred this plan until after the WU-09 smoke test. Amendment A4 moved every live check into
one final window, so this plan is written now: each unit is built and checked locally for free, and its live red
check is listed in `docs/live-window.md`. Facts that only the window can confirm are stated as assumptions with a
fallback. The `Done when` conditions in `spec.md` are unchanged.

## Pinned versions

`hashicorp/azurerm ~> 5.13` (5.13.0), `Azure/azapi ~> 2.13`, `hashicorp/azuread ~> 3.10`, `hashicorp/random ~> 3.9`;
`snowflakedb/snowflake` stays at 2.22.1. Synapse Spark 3.5 (Spark 3.5.5, Java 11 per release notes, Delta 3.2.1).
SQL Server stand-in `mcr.microsoft.com/mssql/server:2022-CU27-GDR1-ubuntu-22.04`. Python: `pyodbc==5.4.0`,
`azure-identity==1.27.0`. The dev image adds Azure CLI and Microsoft ODBC Driver 18.

## What runs locally, what waits

| Unit | Local check (free) | Live red check (window) |
|---|---|---|
| WU-09 | `tests/spark/test_smoke_job.py` (A5) | quota, cold start, CDC on the free database |
| WU-10 | `terraform validate`, `terraform test` with mock providers | past `expires_at` group deleted within 15 min; budget $12 |
| WU-11 | `terraform test`; unit tests for TTL and the leftover check | `make up && make down`, leftover check finds nothing |
| WU-12 | CDC, watermark and replay against SQL Server 2022 in Docker | second run lands zero rows; replay adds no duplicates |
| WU-13 | ADF-shaped bronze through the WU-05 Spark job; TTL warning test | `make up && make demo && make down` on `small`; cost |
| WU-14 | ADR drafts | numbers filled from the window |

`terraform test` with `mock_provider` (Terraform 1.7+, dev image has 1.16.6) asserts the plan's attributes (tags,
sizes, auto-pause, budget amount, role scopes) without credentials. It proves the configuration says what the plan
says, not that Azure accepts it; that is the window's job.

## Decisions for the owner

Each has a recommended option. Approving the plan approves the recommendations unless stated otherwise.

**D1. Free-offer Azure SQL database in Terraform.** `azurerm` 5.13 cannot set `useFreeLimit` (research §2).
- (a) Recommended: `azapi_resource` `Microsoft.Sql/servers/databases` with `useFreeLimit = true`,
  `freeLimitExhaustionBehavior = "AutoPause"`; the server stays `azurerm_mssql_server`. Keeps AC-16 (everything
  by Terraform); switch to `azurerm` when PR #32055 ships.
- (b) `az sql db create --use-free-limit` from a script: not declarative, drifts.
- Reversal: replace the resource; the database holds no state between sessions (D5).

**D2. Snowflake external volume and catalog integration: persistent, one consent.** Azure consent for
Snowflake's multi-tenant app can take an hour or more to propagate (research §6), which a 30-minute session cannot
absorb.
- (a) Recommended: the data lake account has a fixed name (variable, default derived from the project) and is
  recreated each session at the same URL. `infra/snowflake` owns `snowflake_external_volume` (`allow_writes =
  false`) and `snowflake_catalog_integration_object_storage` (`DELTA`), so consent is given once, in the window's
  first hour. Each session only assigns Storage Blob Data Reader to the already existing service principal.
- (b) Volume per session with a new account name: consent and principal lookup each session, risk of a session
  lost to propagation.
- Reversal: move the two resources to `infra/session`.

**D3. Who creates the Iceberg tables.** Delta Direct needs `_delta_log` at `BASE_LOCATION` when the table is
created, and only the owner can `REFRESH` (research §6); the Terraform resource is preview.
- (a) Recommended: `make demo`, after the Spark step, runs `scripts/refresh_silver.py` as `TRANSFORMER`:
  `create or replace iceberg table SILVER.<t> ... auto_refresh = false` per silver table. A new lake every session
  means a new Delta log, so replacing is correct and cheap (metadata only). `infra/snowflake` adds schema `SILVER`
  (readable by `TRANSFORMER` only, holds clear PII) and grants `USAGE` on the volume and integration.
- (b) `snowflake_iceberg_table_from_delta_files` (preview) in `infra/session`: would need the Delta log before
  `make up` finishes.
- Reversal: drop schema `SILVER`; dbt falls back to `silver_source: raw`.

**D4. Local stand-in for Azure SQL.** Azurite cannot emulate ADLS Gen2 and ADF cannot run locally, but the CDC
logic can.
- (a) Recommended: SQL Server 2022 Developer container (`make mssql-up`, on `aml-net`, no host port, `sa` password
  generated into git-ignored `.secrets/mssql-sa`). All CDC logic lives in T-SQL (`source_db/sql/`): table DDL, CDC
  enablement, control table, `etl.open_window` and `etl.commit_window` procedures, and the net-changes query. ADF
  only calls them. Tests drive the same sequence ADF runs (open window, run the query, write Parquet, commit) and
  feed the result to the WU-05 Spark job.
- (b) Test only in the window: the most failure-prone logic (LSN windows, replay) would be debugged on the clock.
- Difference kept in mind: locally SQL Agent runs capture; Azure SQL uses its own scheduler every 20 s. Tests wait
  for capture with `sys.sp_cdc_scan` rather than sleeping.

**D5. Source database state between sessions.** CDC cleanup and a fresh generator run each session.
- (a) Recommended: `make demo` resets the source: drop and recreate tables, enable CDC, reset the control table,
  then the seeder applies the generator's snapshot and batches as DML, so CDC captures real changes. Nothing in the
  persistent database matters between sessions. A watermark below `sys.fn_cdc_get_min_lsn` fails the run loudly.
- (b) Keep state and continue the watermark: depends on CDC retention and on days between sessions.
- Reversal: none needed; the reset is one script.

**D6. Auto-destroy permissions.** The Logic App deletes resource groups.
- (a) Recommended: delete only groups tagged both `managed_by = aml-session` and `expires_at` in the past; its
  identity gets a custom role with `Microsoft.Resources/subscriptions/resourceGroups/read` and `/delete` at
  subscription scope. If the window shows that is not enough to delete contained resources, fall back to
  Contributor and record it.
- (b) Contributor from the start.

**D7. Authentication to Azure.** No passwords anywhere.
- (a) Recommended: SQL server with Entra-only auth (`azuread_authentication_only = true`), the owner as Entra
  admin. The laptop (dev container) uses `az login --use-device-code` with `AZURE_CONFIG_DIR=/work/.secrets/azure`
  (git-ignored) and an access token for `pyodbc`; ADF and Synapse use system-assigned managed identities with
  role assignments in Terraform; `make up` creates the ADF contained database user. Snowflake reaches the lake
  through the consented principal (D2).
- (b) SQL authentication with a Terraform-generated password: a secret in state and in `.env`.

## Work units

Every unit lands as its own commit, reversible by `git revert`; Azure resources additionally by `terraform destroy`
of their stack.

### WU-09 Azure account and smoke test (person, then agent)
- Files: `scripts/azure-smoke.sh`, `docs/live-window.md`.
- Approach: the owner signs up (card, identity). The script creates a resource group tagged `expires_at` (now +
  30 min) and `managed_by = aml-session`, a Synapse workspace with a 3 x Small Spark 3.5 pool, submits a trivial
  job that prints `java -version`, the Delta version and `SHOW TBLPROPERTIES` of a new table, records the cold
  start, and deletes the group on exit (`trap`). CDC on the free database is checked in WU-10, which creates it.
- Invariants: the group is deleted even when the script fails.
- Fallback (intent): Spark quota zero, upgrade to pay-as-you-go and record it in this plan.
- Local check: `bash -n`, `shellcheck`. Live: the job prints its versions; cold start written to the cost report.

### WU-10 Azure bootstrap
- Files: `infra/bootstrap/*.tf`, `infra/bootstrap/workflow/auto_destroy.json`, `infra/bootstrap/tests/*.tftest.hcl`,
  `scripts/bootstrap-test.sh`, Makefile `bootstrap`, `bootstrap-test`.
- Approach: local state (D3 of PLAN-001). Persistent resource group with: state storage account (container
  `tfstate`, versioning on), Consumption Logic App with system-assigned identity, recurrence every 5 minutes, HTTP
  GET of resource groups filtered by tag, `For_each`, delete when `managed_by` matches and `expires_at` is in the
  past (D6); `azurerm_consumption_budget_subscription` $12 monthly with actual 50 % and 100 % and forecast 100 %
  notifications; SQL server with Entra-only auth (D7) and the free database via azapi (D1). `infra/snowflake`
  migrates its state to the new backend.
- Invariants: no resource here costs more than cents per month idle; the Logic App never deletes a group without
  `managed_by = aml-session`.
- Local check: `terraform test` asserts budget amount 12 and thresholds, recurrence 5 minutes, the tag guard in
  the workflow JSON, `useFreeLimit = true` with `AutoPause`, Entra-only auth.
- Live red check (`make bootstrap-test`): a group tagged with a past `expires_at` is gone within 15 minutes; a group
  with a past `expires_at` but no `managed_by` tag survives (negative control); the budget exists at $12.

### WU-11 Session infrastructure and run contract
- Files: `infra/session/*.tf`, `infra/session/tests/*.tftest.hcl`, `infra/snowflake/` (schema `SILVER`, external
  volume, catalog integration, grants; D2, D3), `scripts/session.py` (up, extend, down, ttl), `scripts/leftovers.py`,
  `tests/scripts/`, Makefile `up`, `extend`, `down`, `check-leftovers`, `docker/dev.Dockerfile` (Azure CLI, ODBC
  Driver 18), `.gitignore`, `.env.example`.
- Approach: one resource group tagged `expires_at` and `managed_by`; ADLS Gen2 (`is_hns_enabled`, LRS, fixed name,
  containers `bronze`, `silver`, `synapse`); Synapse workspace (Entra-only, managed identity) and a 3 x Small Spark
  3.5 pool with auto-pause 5 minutes, created first so its cold start overlaps the rest; ADF with managed identity,
  linked services and the pipeline (WU-12); role assignments for ADF, Synapse and Snowflake's principal; SQL firewall
  rules for Azure services and the caller's IP. `expires_at` is ignored by Terraform (`ignore_changes`), so `make
  extend` updates the tag through the CLI without drift. `make down` runs `terraform destroy`, then the leftover
  check.
- Leftover check: lists resources in the subscription and fails on anything outside the persistent set (the
  bootstrap group and its contents, Synapse's managed group while it is being deleted is reported, not ignored).
- Invariants: every billable session resource is inside the tagged group; `make up` sets `expires_at` to now + 30
  minutes and `make extend` adds 30 minutes to the current value, not to now.
- Local check: `terraform test` (tags, pool size and auto-pause, HNS, no public blob access); unit tests for the TTL
  arithmetic and for the leftover classifier on recorded `az resource list` JSON, including a negative control
  with one stray resource.
- Live red check: `make up && make down`, leftover check exits 0; with one resource created outside Terraform it
  exits non-zero.

### WU-12 ADF CDC ingestion
- Files: `source_db/` (package: `seed.py` applies generator output as DML, `sql/*.sql`), `infra/session/adf/`
  (pipeline JSON templates), `tests/source_db/`, Makefile `mssql-up`, `mssql-down`.
- Approach: control table `etl.cdc_tables (table_name, capture_instance, last_lsn, last_window_id)`; adding a table
  is one row. Pipeline: Lookup the control table, `ForEach` table: `etl.open_window` returns `from_lsn` (next after
  `last_lsn`), `to_lsn` (`sys.fn_cdc_get_max_lsn()`), `window_id`; if the window is empty, skip; Copy with the
  net-changes query to `bronze/core_banking/<table>/batch_<window_id>.parquet`, the layout the WU-05 job already
  reads; then `etl.commit_window`. A failed copy leaves the watermark unmoved, so the next run repeats the window
  and the LSN guard in the Spark MERGE makes it a no-op.
- Invariants: the query in the pipeline JSON is rendered from the same `.sql` file the tests run (no copy); the
  watermark only moves after a successful copy; a watermark below the capture instance's minimum LSN fails.
- Local check: against SQL Server 2022: a second run with no changes opens an empty window; replaying a committed
  window and merging it again leaves silver counts and checksum unchanged; a new row in `etl.cdc_tables` brings a
  new table without code change; the stale-watermark guard fails (negative control).
- Live red check: the same three conditions through ADF in the session.

### WU-13 End-to-end slice and cost
- Files: `spark_jobs/synapse_main.py` (abfss paths, no other change), `scripts/refresh_silver.py`, `scripts/demo.py`
  (steps and TTL warning), `reconcile/` (source layer read from the source database), `dbt/models/sources.yml`
  (schema `SILVER`), `docs/cost-report.md`, Makefile `demo`.
- Approach: `make demo` = reset and seed the source (D5), trigger the ADF pipeline and wait, submit the Spark job to
  the pool, refresh Iceberg tables (D3), `dbt build --vars '{silver_source: iceberg}'`, reconcile. Each step logs
  wall time. Before each step the TTL is read from the group tag; under 10 minutes it warns and names `make
  extend`. The reconciler's source layer queries the source database per booking date (count, sum, key checksum in
  T-SQL) instead of the generator's control file, so AC-11 compares the real source.
- Invariants: dbt models do not change between `raw` and `iceberg`; the source key checksum in T-SQL equals the
  generator's.
- Local check: ADF-shaped bronze from WU-12 through the Spark job gives the same silver as the generator path; the
  T-SQL checksum equals the Python one; the TTL warning fires at 9 minutes and not at 11.
- Live red check: `make up && make demo && make down` on `SCALE=small` in one session; cost report lists Azure and
  Snowflake cost, cold start and wall time per step.

### WU-14 ADRs for the slice
- Files: `docs/adr/0001-delta-to-snowflake-via-iceberg.md`, `0002-cdc-with-explicit-lsn-watermark.md`,
  `0003-tag-based-masking-and-row-access.md`.
- Approach: drafted now with context, decision, rejected alternatives; measured numbers added after the window.
  The owner approves.

## Execution order

WU-12 (largest local surface), then WU-10, WU-11, WU-13, WU-14 drafts. WU-09 runs first in the window, then each
unit's live check in order.

## Stop conditions

Work stops and this plan returns to the owner if: the free database cannot have CDC (fallback: serverless General
Purpose paid by use, cents per session); Spark quota is zero and the upgrade is refused; Delta Direct is not
available on the trial; Snowflake's principal does not appear within the window's first two hours; or a change
touches a file outside the lists above.

## Amendments

- **A1 (WU-12, 2026-11-06), approved by owner, option (a).**
  - Files beyond the WU-12 list: `infra/session/adf_pipeline.tf` (only the `locals` that render the activities;
    WU-11 adds the resources), `tests/infra/test_adf_pipeline.py` (renders the template with `terraform console`
    and checks the query equals `net_changes.sql` and that `CommitWindow` depends on `LandWindow` succeeding),
    `docker/dev.Dockerfile` (ODBC Driver 18 `18.7.1.1-1` now; the Azure CLI stays in WU-11), `pyproject.toml` and
    `uv.lock` (the pins listed above), `CLAUDE.md`, `docs/live-window.md` (also the missing WU-08 row).
  - The local stand-in is `source_db/ingest_local.py`; `source_db/seed.py` waits for capture by probing the batch's
    last change in its change table above the pre-batch maximum LSN, which works with SQL Agent locally and with
    Azure SQL's scheduler, instead of `sys.sp_cdc_scan` (not available on Azure SQL).
  - `reset` drops every `dbo` table, not only the three core tables, so a table added through the control table
    does not survive the session (found by a test failing on a reused database).
  - Schema drift at the source (AC-07): SQL Server CDC does not capture a column added after
    `sp_cdc_enable_table`. `etl.rotate_capture_instance`, run by the database owner after the `ALTER TABLE`
    (`source_db.seed.add_column`), creates a second capture instance and marks it pending. `etl.open_window` reads
    nothing until capture has initialised the new instance, then reads the old one only up to the LSN below the new
    one's start, then switches the control row; the pipeline and the Spark job are unchanged. The next rotation
    drops the retired instance (two per table at most). Test: changes made before and after the column is added,
    silver equals the source row for row with the new column populated; negative controls (no cap at the boundary,
    switch without draining) go red.
- **A2 (WU-10, 2026-11-06), approved by owner, 5-minute recurrence kept.** The owner tears down the bootstrap
  stack after the window, so the idle workflow cost does not accrue.
  - Files beyond the WU-10 list: `docker/dev.Dockerfile` (Azure CLI `2.91.0-1~bookworm`, moved here from WU-11:
    `make bootstrap` and its live check need `az`), `infra/snowflake/versions.tf` (`backend "azurerm"`, key
    `snowflake.tfstate`) and `scripts/sf-test.sh` (init with `.secrets/backend.hcl` and `-migrate-state`): the
    migration the WU-10 approach already names, `.env.example` (`ARM_SUBSCRIPTION_ID`,
    `TF_VAR_budget_contact_email`), `docs/live-window.md`, Makefile `az-login` (device-code sign-in into
    `.secrets/azure`) and the missing space in `.PHONY` between `mssql-down` and `lint` (left by A1).
  - Names are derived from the subscription id (`amltfstate<8 hex>`, `aml-source-<8 hex>`), so no variable is needed
    and a rebuilt bootstrap keeps its URLs. The bootstrap group is tagged `managed_by = aml-bootstrap`; a test fails
    if it ever carries `aml-session`.
  - The workflow is a recurrence trigger and two `azurerm_logic_app_action_custom` actions whose JSON is
    `infra/bootstrap/workflow/auto_destroy.json`; the delete sits in an `If` that rechecks the tag and compares
    `ticks(expires_at)` with `ticks(utcNow())`, besides the tag filter on the list call.
  - The free database uses ARM API `2025-01-01`, the newest stable version with `useFreeLimit`.
  - Cost of the idle workflow: about 26,000 actions and trigger runs a month at 5-minute recurrence, above the 4,000
    free, about $0.55 a month. That breaks the WU-10 invariant "cents per month" only if cents mean under $0.10;
    kept at 5 minutes because the live check expects deletion within 15.
  - `make test` also runs `terraform test` for `infra/bootstrap`; `make lint` validates it.
- **A3 (WU-11, 2026-11-07), approved by owner 2026-11-10.** `make teardown` approved in principle by the owner
  on 2026-11-06; the rest below was approved with the WU-11 commit.
  - Files beyond the WU-11 list: `scripts/teardown.sh` and Makefile `teardown` (`CONFIRM=yes` required: session down,
    then destroy `infra/snowflake`, then `infra/bootstrap`), `scripts/snowflake-tf-env.sh` (the environment to
    `TF_VAR_*` mapping and backend init shared by `sf-test.sh` and `teardown.sh`, now also the tenant and lake
    names from `infra/bootstrap`), `infra/bootstrap/outputs.tf` (`tenant_id`, `name_suffix`,
    `lake_storage_account_name`, `sql_server_id`), `tests/infra/test_adf_pipeline.py` (renders the new module),
    `docs/live-window.md`. `.gitignore` and `.env.example` need no change.
  - The ADF activities render moved from `infra/session/adf_pipeline.tf` to the module `infra/session/adf/`:
    `terraform console` refuses to run in a root module whose backend is not initialised, and the test must run
    without credentials.
  - `infra/session` reads `infra/bootstrap` through `terraform_remote_state` on its local state file. The lake name
    is fixed in `infra/bootstrap` and passed to `infra/snowflake` as a variable, so the external volume URL and the
    lake agree without either stack reading the other's state.
  - The external volume uses `azure://<account>.blob.core.windows.net/silver/`, the form Snowflake documents; the
    research note's `.dfs.` form is only required for remote catalogs such as Unity Catalog.
  - Snowflake's lake role is created only when `infra/snowflake` has an output for its app's client ID; before
    consent `make up` still works and says Snowflake cannot read the lake.
  - The pipeline identity gets `select` and `execute` at database scope, not on schemas: `make demo` drops and
    recreates the `etl` schema (D5), which drops schema grants (a mutation to schema scope turns the test red). It
    cannot rotate capture instances (needs `db_owner`; tested).
  - Live targets run without `MSSQL_HOST` (`IN_AZURE` in the Makefile), so `source_db.connection` reaches Azure SQL.
  - Leftover fixtures follow the CLI's JSON shape but are written by hand, not recorded; the window confirms them.
  - SQL firewall rules sit on the persistent server: if the auto-destroy workflow deletes the group instead of
    `make down`, they remain until the next `make up` or `make down`, which still holds them in state.
  - Security review after the commit, approved by owner 2026-11-10:
    - Snowflake's service principal is looked up by the app's client ID, parsed from the consent URL, not by display
      name: display names are not unique in a tenant, so a look-alike app could have received the lake role.
      `snowflake_client_id` accepts only a GUID; a `terraform test` run passing a name expects the validation to fail.
    - Accepted risk: the `0.0.0.0` "Azure services" SQL firewall rule admits connections from any Azure tenant. The
      server allows Entra authentication only, so a caller still needs a token for this tenant with a database user,
      and the rule exists only during a session. The alternatives (ADF managed virtual network with a private
      endpoint, or a self-hosted integration runtime on a VM) bill by the hour and exceed the session budget.
- **A4 (WU-13, 2026-11-23), approved by owner.**
  - Files beyond the WU-13 list: `infra/snowflake/roles.tf` (`CREATE VIEW` on `SILVER` for `TRANSFORMER`),
    `tests/scripts/test_demo.py` (TTL warning), `tests/reconcile/test_source_db_totals.py` (T-SQL against the local
    SQL Server), `docs/live-window.md`. Added while implementing: `tests/scripts/test_refresh_silver.py` (view and
    Iceberg SQL) and one test in `tests/spark/test_bronze_to_silver.py` (the Synapse entry point builds the same
    silver through Hadoop file listing).
  - Silver in Snowflake is a view over each Iceberg table: `SILVER.<T>_DELTA` (Delta Direct) and `SILVER.<T>`
    selecting every column by the exact name `DESCRIBE` reports, aliased unquoted. Spark writes lowercase column
    names, and whether unquoted references resolve against them on a Delta-based Iceberg table is not documented
    (Snowflake documents case-insensitive resolution only for catalog-linked databases). The view keeps the dbt
    models unchanged either way.
  - `spark_jobs/synapse_main.py` lists bronze files through Spark's Hadoop file system: `bronze_to_silver.run` globs a
    local path. It reuses `merge_batch` and `KEYS` unchanged; `spark_jobs` is shipped as a zip with
    `az synapse spark job submit --python-files`, and the job runs on the driver plus 2 Small executors (the pool's 3
    nodes).
  - The ADF pipeline is started and polled through `az rest` on the ARM API (`createRun`, `pipelineruns`), so the dev
    image needs no `datafactory` CLI extension.
  - `make demo` seeds every batch, then runs the pipeline once: one net-change window per table. Vault history per
    batch stays covered by `make demo-local`. At its start it deletes `core_banking/` in the `bronze` and `silver`
    containers, because the source reset restarts window ids and a second demo in one session would mix runs.
  - The reconciler takes `--source-db` as the alternative to `--control`, and reads the silver Delta table from the
    lake through `deltalake` with the Azure CLI credential.
- **A5 (WU-09, 2026-11-23), approved by owner.** The smoke test runs on the session stack instead of a script of its
  own: `scripts/smoke.py`, Makefile `smoke`, `spark_jobs/smoke_job.py`, `tests/spark/test_smoke_job.py`, and the
  Spark submit in `scripts/demo.py` moved into `run_spark_job`, shared by both. Replaces `scripts/azure-smoke.sh`.
  - Why: `az synapse workspace create` requires a SQL administrator login and password, against D7; and the script
    would duplicate `infra/session` (lake, workspace, pool, roles, firewall) in a second place that can drift. The
    dev image has no shellcheck, so the planned local check could not run without another image change.
  - Window order: `make az-login`, `make bootstrap` (free when idle), `make up`, `make smoke`, `make down`, then the
    other rows of `docs/live-window.md`. A zero Spark quota shows as `make up` failing to create the pool, after the
    bootstrap already exists; `make teardown` removes it.
  - `make smoke` submits `smoke_job.py` on the pool; the job writes one row (Java and Spark versions) as a new Delta
    table in the `synapse` container. The script reads the table back through `deltalake`: the row, the Delta version
    from the commit's `engineInfo`, the protocol and table features (deletion vectors on by default or not) and the
    table properties. Cold start is submit to the first poll past `starting` (15 s resolution). It then resets the
    source database (D5) and requires CDC enabled with a change table per core table; otherwise exit 1.
  - Local check: the job and the report run against local Spark and Delta (Java 11, Spark 3.5.5, Delta 3.2.1).
- **A6 (live window, 2026-12-08), approved by owner.** Found by the first `make sf-ping`: `000006: Configuration
  error: Insecure file permissions on .secrets/snowflake.p8: File is writable by group or others`. Docker Desktop on
  Windows reports bind-mounted files as mode 0777, and `snowflake-connector-python` 5.1.0 refuses such a key file.
  - Files: `loader/load_dev.py` (`snowflake_private_key()`: reads the encrypted key and decrypts it in memory with
    the passphrase), `scripts/sf_ping.py` and `tests/snowflake/test_roles.py` (pass `private_key=` instead of the
    path), Makefile `sf-ping` (`python -m scripts.sf_ping`, so the import resolves), `tests/loader/test_snowflake_key.py`
    (a 0666 key decrypts; a wrong passphrase fails), `.env.example` (`SNOWFLAKE_ROLE`, `_WAREHOUSE`, `_DATABASE`
    commented out: an empty value overrides dbt's `env_var()` default).
  - dbt-snowflake and the Terraform provider read the key file themselves and are unaffected. Rejected:
    `unsafe_skip_file_permissions_check`, which also turns off the check for the connector's other files.
  - Live: `make sf-ping` prints `account=<org>-<account> user=<user> region=AZURE_WESTEUROPE`.
- **A7 (live window, 2026-12-08), approved by owner.** The first `make az-login` failed in the browser with
  `AADSTS530035` (blocked by the tenant's security defaults): device-code sign-in, the only flow the browserless dev
  container can use, is what security defaults block.
  - Files: Makefile `az-login` (the host's Azure CLI with `AZURE_CONFIG_DIR` set to `.secrets/azure` and the token
    cache unencrypted, then `az login` in the browser), `CLAUDE.md` (the host needs the Azure CLI).
  - The dev container keeps reading `.secrets/azure`; on Windows the CLI would otherwise encrypt the cache with
    DPAPI, which the Linux container cannot read. The cache was already unencrypted inside the container, so nothing
    is stored less safely than before. Rejected: turning security defaults off (drops MFA for the tenant).
  - The broker is off too (`core.enable_broker_on_windows=false`): with it, the first sign-in left access and ID
    tokens but no refresh token in `msal_token_cache.json`, and Terraform in the container failed with `Can't find
    token from MSAL cache`. `az account clear` drops that half-written cache before signing in again.
  - Live: after `make az-login`, `make bootstrap` in the container read the subscription and planned 13 resources.
- **A8 (live window, 2026-12-13), approved by owner.** The first `make bootstrap` created the resource group, the
  budget and the custom role, then Azure refused the storage account, the SQL server and the Logic App:
  `RequestDisallowedByAzure: ... The selected region is currently not accepting new customers`. `westeurope` takes no
  new trial subscriptions; this is the fallback WU-10 named.
  - Files: `infra/bootstrap/variables.tf` (`location` defaults to `swedencentral`; the session stack takes the
    region from the bootstrap outputs), `docs/live-window.md` (WU-10 fact).
  - Snowflake stays in `AZURE_WESTEUROPE`: Snowflake supports an external volume in another region, and the storage
    account pays the cross-region egress on reads (megabytes here). The cost report's estimates used `westeurope`
    prices; the measured column is what counts.
  - Reversed by the old default; if `swedencentral` refuses too, the next try is another region the same way.
  - Live: in `swedencentral` the SQL server, the free database and the state account were created.
- **A9 (live window, 2026-12-14), approved by owner.** The same run then failed on the Logic App with
  `MissingSubscriptionRegistration: The subscription is not registered to use namespace 'Microsoft.Logic'`:
  azurerm 5 registers no resource providers by default (`resource_provider_registrations = "none"`), and a new
  subscription has only a few registered.
  - Files: `infra/bootstrap/providers.tf` (`Microsoft.Logic`, `Microsoft.Sql`, `Microsoft.Storage`),
    `infra/session/providers.tf` (`Microsoft.DataFactory`, `Microsoft.Sql`, `Microsoft.Storage`, `Microsoft.Synapse`)
    in `resource_providers_to_register`. Registration is free and idempotent; the list names only what each stack
    creates. Rejected: `az provider register` by hand (not reproducible on the next subscription).
  - The state account was created, but its read-back failed twice with `404 ResourceNotFound`: the file service of a
    new account answered only about 105 s after creation. Terraform marks the account tainted and would replace it on
    every rerun, into the same 404. Its settings matched the code, so `terraform untaint` and a rerun finished it.
  - Live (2026-12-15): `make bootstrap` ends with `Apply complete! Resources: 2 added, 1 changed, 0 destroyed`.
