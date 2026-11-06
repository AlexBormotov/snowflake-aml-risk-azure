---
id: PLAN-001
title: Local phase of SPEC-001 (WU-01 to WU-08)
spec: SPEC-001
research: docs/research/2026-11-05-local-slice.md
owner: repository owner
status: approved by owner on 2026-11-05, D1-D3 as recommended
---

# PLAN-001: Local phase of SPEC-001 (WU-01 to WU-08)

Covers the work units that need no Azure. WU-09 to WU-14 get `PLAN-002` after the WU-09 smoke test, because their
facts (Spark quota, Java version on Synapse, Delta-based Iceberg on a trial account) are only checkable live.

## Pinned versions

From the research record. Python 3.11 (Synapse 3.5 ships 3.11.11; `snowflake-connector-python` 5.x needs >= 3.11),
`pyspark==3.5.5`, `delta-spark==3.2.1`, Java 11 in the container, `dbt-core==1.12.6`, `dbt-snowflake==1.12.5`,
`automate_dv` 0.11.5, Terraform provider `snowflakedb/snowflake ~> 2.22`, `ruff==0.17.3`, `pytest==9.2.0`.

## Decisions for the owner

Each has a recommended option. Approving the plan approves the recommendations unless stated otherwise.

**D1. Where local Spark runs.**
- (a) Recommended: a dev container (`python:3.11` + Temurin 11). `make test` and `make spark` run pytest and Spark
  jobs inside it. Matches the Linux CI agent and the Synapse Java 11 build; no `winutils.exe`.
- (b) Natively on Windows with the installed Java 17: faster loop, but needs Hadoop `winutils.exe` and diverges from
  Synapse and CI.
- Reversal: either is a Makefile change.

**D2. How tags and row access policies reach dbt-built tables.**
dbt materialises tables with `CREATE OR REPLACE`, which drops tag assignments and policy attachments. Terraform
resources (`snowflake_tag_association`) would drift on every `dbt build`.
- (a) Recommended: Terraform owns the tag `PII`, the masking policy bound to it (`masking_policies` on
  `snowflake_tag`), the row access policy and the mapping table. dbt attaches them in a post-hook macro driven by
  column `meta` (`pii: true`) and model `meta` (`row_access: segment`), so attachment survives every rebuild.
- (b) `snowflake_execute` in Terraform after each dbt run: couples two tools' run order and still loses on rebuild.
- Reversal: remove the post-hook; policies stay defined but unattached.

**D3. Terraform state for `infra/snowflake` before Azure exists.** Local state now, migrated with
`terraform init -migrate-state` to the Azure backend in WU-10. Alternative (HCP Terraform) was rejected in Q12.

## Work units

Every unit lands as its own commit, reversible by `git revert`. Snowflake objects are additionally reversible by
`terraform destroy` on `infra/snowflake`; dev data by dropping the `RAW` schema.

### WU-01 Repository tooling
- Files: `pyproject.toml`, `uv.lock`, `.python-version`, `Makefile`, `.gitattributes`, `.env.example`,
  `docker/dev.Dockerfile`, `CLAUDE.md` (commands section only).
- Approach: `uv` project, `ruff` for lint and format check, pytest. `make lint` and `make test` run inside the dev
  container (D1a); the container mounts the repository.
- Invariants: CI and a person run the same targets; all text files are LF.
- Red check: `make lint test` fails on a deliberately introduced lint error and on a deliberately failing test
  (negative control, done once and reverted).

### WU-02 Core banking generator
- Files: `generator/` (package), `tests/generator/`.
- Approach: `numpy` RNG seeded once; customers with segment `RETAIL`/`SME`, accounts in EUR/USD/GBP, transactions
  as transfers between accounts. 200 mule networks planted as fan-in/fan-out chains sharing devices and addresses;
  labels written to `ground_truth/mule_accounts.parquet`. Output is a snapshot plus N change batches shaped like
  `cdc.fn_cdc_get_net_changes_*` output (`__$start_lsn`, `__$operation` 1 delete / 2 insert / 4 update, data
  columns), so bronze has the same shape locally and from ADF later. Amounts in `amount_minor` (int64).
- Source control totals per batch: row count, `sum(amount_minor)` and key checksum per business date, computed from
  the source state after the batch, written to `control_totals.parquet`.
- Invariants: same seed gives byte-identical files; key checksum = sum over keys of
  `int(md5(key)[:15], 16)` (fits NUMBER(38,0) and Spark `decimal(38,0)` without overflow at `large`).
- Red check: tests for determinism, counts within 5%, 200 labelled networks, and at least one SCD2 change, one
  backdated correction and one delete per batch.

### WU-03 Snowflake account (person)
- Owner creates the trial (Enterprise, Azure West Europe). Agent supplies `scripts/gen-keypair.sh` (RSA 2048,
  PKCS#8, `-v2 aes-256-cbc`); private key goes to a git-ignored path, the public key to the Terraform variable.
- Red check: `scripts/sf-ping.py` authenticates with `SNOWFLAKE_JWT` and prints the account identifier.

### WU-04 Snowflake Terraform
- Files: `infra/snowflake/*.tf`, `infra/snowflake/sql/`, `tests/snowflake/test_roles.py`.
- Approach: provider `~> 2.22`, stable resources only (no `preview_features_enabled`): `snowflake_database`,
  `snowflake_schema` (`RAW`, `VAULT`, `MART`, `AUDIT`, `GOVERNANCE`), `snowflake_warehouse` (XS, `auto_suspend = 60`),
  `snowflake_resource_monitor`, `snowflake_account_role` x5, `snowflake_grant_privileges_to_account_role`,
  `snowflake_service_user` for Terraform, dbt and the loader with `rsa_public_key`, `snowflake_tag` `PII` with
  `masking_policies`, `snowflake_masking_policy` (clear for `AML_INVESTIGATOR`, masked otherwise),
  `snowflake_row_access_policy` reading `GOVERNANCE.ROLE_SEGMENT_MAP`.
- Invariants: no object is created by hand; `terraform plan` after `apply` shows no changes.
- Red check: `make sf-test` queries a fixture table as each role: clear PII only for `AML_INVESTIGATOR`; zero `SME`
  rows for `AML_ANALYST` mapped to `RETAIL`; warehouse `AUTO_SUSPEND = 60` under the monitor. Negative control: map
  `AML_ANALYST` to both segments and the row test goes red.

### WU-05 Spark bronze to silver
- Files: `spark_jobs/` (package, no Synapse-specific imports), `tests/spark/`.
- Approach: read bronze change rows, keep the last change per key by `__$start_lsn`, `MERGE` into silver Delta:
  delete on operation 1, upsert on 2 and 4. Schema evolution through
  `spark.databricks.delta.schema.autoMerge.enabled`. Tables created with `delta.enableDeletionVectors = false`
  explicitly; no column mapping, row tracking or change data feed.
- Invariants: MERGE is idempotent per batch; silver holds the current source state; the key checksum computed in
  Spark (`conv(substr(md5(key),1,15),16,10)` cast to `decimal(38,0)`) equals the generator's.
- Red check: tests for replaying a batch (counts and checksum unchanged), a new source column appearing in silver,
  a delete removing the row, and checksum equality with the generator.

### WU-06 Interim loader (dev only)
- Files: `loader/load_dev.py`, `tests/loader/`.
- Approach: snapshot silver to Parquet, `PUT` to a user stage, `COPY INTO RAW.<table>` with
  `MATCH_BY_COLUMN_NAME`, truncate-and-load. Used only when the dbt variable `silver_source` is `raw`.
- Invariants: loader is never called by `make demo` in the Azure phase.
- Red check: `make load-dev` compares row counts and `sum(amount_minor)` with silver and exits non-zero on mismatch.

### WU-07 dbt Data Vault and mart
- Files: `dbt/` (project, `packages.yml` pinning `automate_dv` 0.11.5, `profiles.yml` reading env vars), `dbt/macros/`
  (governance post-hook from D2).
- Approach: sources switch on `var('silver_source')` (`raw` now, `iceberg` in PLAN-002). Staging with
  `automate_dv.stage` (hash keys and hashdiffs, MD5); hubs `customer`, `account`, `transaction`; links
  `customer_account`, `account_transaction`; satellites (customer SCD2 on address and segment, transaction
  amount); `pit_customer`; `mart_customer_account_daily` with the customer segment as of each date from the PIT.
- Invariants: models do not change when the source variable changes; money stays integer minor units.
- Red check: `dbt build` with singular tests: the customer satellite holds both versions after an SCD2 change; the
  mart changes only the date hit by a backdated correction; the governance post-hook leaves PII columns tagged and
  the mart under the row access policy after a full rebuild.

### WU-08 Reconciliation
- Files: `reconcile/` (package), `dbt/models/audit/` or `infra/snowflake` for the audit table, `tests/reconcile/`.
- Approach: per source and business date, read control totals (source), compute totals from silver (Spark) and the
  mart (Snowflake), write one row per layer pair to `AUDIT.RECONCILIATION` with both values and a run id.
- Invariants: comparisons are exact integer equality; the first differing layer is named.
- Red check: clean run exits 0; negative control alters one cent in the mart and the run exits non-zero naming
  `mart`.

## Execution order

WU-01, then WU-02 and WU-03 in parallel, then WU-05 with WU-04, then WU-06, WU-07, WU-08. Each unit's red check runs
before its commit. Superseded by A4: live red checks run in the final window.

## Stop conditions

Work stops and this plan returns to the owner if: a pinned version proves incompatible; `automate_dv` fails on dbt
1.12 (fallback candidate: `datavault4dbt`, which has no bridge macro); a policy cannot be attached as in D2; or a
change touches a file outside the lists above.

## Amendments

- **A1 (WU-01, 2026-11-05), approved by owner.** Two files outside the WU-01 list were needed:
  `tests/test_repository.py`, because pytest exits 5 when no test is collected, so `make test` cannot be green
  without one; it checks the WU-01 invariant that tracked text files are LF. `.gitignore` gained
  `.pytest_cache/` and `.ruff_cache/`.
- **A2 (WU-02, 2026-11-05), approved by owner, including the rule.** Files outside the WU-02 list: `pyproject.toml` and
  `uv.lock` (`numpy==2.4.6`, `pyarrow==26.0.1`, which the approved approach requires), `Makefile` (`make gen`),
  `.gitignore` (`data/`). Rule for later units: dependency pins, a unit's own Make target and ignore entries for
  its outputs are part of the unit and do not need an amendment.
- **A3 (WU-05, 2026-11-05), approved by owner.** Two deviations. (1) Deletes are tombstones, not physical
  deletes: silver keeps `_is_deleted` and `_source_lsn`, and a change applies only when its LSN is newer. A physical
  delete would let a replayed older insert resurrect the key, breaking the WU-12 replay condition; the current view
  (`_is_deleted = false`) still excludes deleted rows, so the WU-05 condition holds. Downstream (WU-06, WU-07,
  WU-08) reads the current view. (2) `docker/dev.Dockerfile` pre-resolves the Delta jars into the image's Ivy cache,
  so each `docker run --rm` does not download them.
- **A4 (all units, 2026-11-06), approved by owner.** Everything that can run locally and for free is built first;
  every check that needs a Snowflake trial or Azure runs in one final live window of about one day, which also
  covers fixes, screenshots and the video. Reason: the Snowflake trial and the Azure credit each last 30 days, and
  `plan.md` had started the trial (WU-03) before any code needed it.
  - The `Done when` conditions in `spec.md` are unchanged; only when they are checked moves. Before the window each
    unit is committed with its local checks green: `terraform validate` and `terraform fmt -check` for
    `infra/snowflake`, unit tests for Python, dbt on Postgres (below). A unit's live red check is marked pending in
    its commit message and run in the window.
  - WU-03 ships its scripts now: `scripts/gen-keypair.sh` and `scripts/sf_ping.py` (underscore instead of the
    planned `sf-ping.py`, a valid module name), `make sf-ping`, the `snowflake-connector-python==5.1.0` pin,
    `.secrets/` in `.gitignore`, a note in `.env.example` that the key path is repository-relative. The trial is
    created at the start of the window.
  - WU-07 adds a local Postgres target for dbt: `dbt-postgres` pinned next to `dbt-snowflake`, a `postgres`
    container started by `make pg-up` on a Docker network shared with the dev image, a `local` target in
    `dbt/profiles.yml`, and `make dbt-build-local`. `automate_dv` supports Postgres, so hubs, links, satellites, the
    PIT, the mart and their tests run locally. The silver tables reach Postgres from local silver (the `raw` source
    shape). Snowflake-only parts (tags, masking, row access post-hook) are skipped on Postgres by adapter check and
    are verified only in the window. Models stay adapter-neutral where `automate_dv` allows; any
    adapter-specific SQL is isolated in macros dispatched by adapter.
  - WU-08 reconciliation runs locally against Postgres for the mart layer, and against Snowflake in the window.
- **A5 (WU-04, 2026-11-06), approved by owner.** (1) `TRANSFORMER` reads PII in clear (`pii_clear_roles`), because
  dbt builds marts from tagged vault columns and would otherwise write masked values; of the reader roles only
  `AML_INVESTIGATOR` reads in clear, as `spec.md` requires. (2) Masking and row access policies check
  `current_role()`, not `is_role_in_session()`: visibility follows the session's primary role only, so inherited
  and secondary roles (including `ACCOUNTADMIN`) cannot widen it; service users have secondary roles off. Files
  beyond the WU-04 list: `docker/dev.Dockerfile` (Terraform 1.16.6), `scripts/sf-test.sh` (the `make sf-test`
  body), `docs/live-window.md` (A4 checklist of deferred checks and unverified facts).
- **A6 (WU-04/WU-07, 2026-11-06), security fix from review.** Reader roles had future `SELECT` grants on `MART`;
  because dbt rebuilds marts with `CREATE OR REPLACE`, each new table was readable before the D2 post-hook attached
  masking and row access. Reader future and all-object grants on `MART` are removed; WU-07 mart models grant
  `SELECT` to reader roles through dbt's `grants` config, which dbt-snowflake applies after post-hooks. A live test
  asserts that no reader role holds a future grant on `MART`.
- **A7 (WU-06/WU-07, 2026-11-06), approved by owner.** Design facts found while building on Postgres:
  - RAW holds silver including tombstones (`_is_deleted`, `_source_lsn` as hex). Data Vault is insert-only, so a
    delete is recorded as a new satellite version with `_is_deleted = true`; current-state models filter it out.
  - The vault's load timestamp is dbt var `load_ts` (wall clock when unset). `scripts/replay_local.py` replays
    the CDC batches through Spark, the loader and dbt in one Spark session and sets `load_ts` per batch on the
    synthetic business clock (batch 0 at the start of history, batch b at its booking window), so satellite
    history and as-of joins line up with booking dates. `make demo-local` runs it; Dagster replaces it later.
  - `pit_customer` is hand-written SQL: automate_dv 0.11 deprecates its `pit()` macro as not fit for purpose.
  - A business vault layer (`bv_transaction_current`, `bv_account_current`) materialises current versions;
    on Postgres the mart over window filters planned as nested loops and ran for over 8 minutes, and
    materialised tables with `ANALYZE` (`refresh_statistics` post-hook, Postgres only) build it in seconds.
  - `postgres__escape_column_name` overrides automate_dv's quoting so upper-case model metadata resolves to the
    same unquoted names on both adapters.
  - The mart carries `debit_key_checksum` (sum of `key_hash(transaction_id)`, macro dispatched per adapter) so
    WU-08 can reconcile count, amount and key checksum per booking date.
  - Files beyond the WU-06/WU-07 lists: `scripts/replay_local.py`, `scripts/__init__.py`, Makefile targets
    `pg-up`, `pg-down`, `load-dev`, `dbt-build`, `demo-local`, `.gitignore` entries for dbt outputs, commented `PG*`
    entries in `.env.example`.
- **A8 (WU-08, 2026-11-06), approved by owner.** Silver totals are read with delta-rs (`deltalake`), not
  Spark: the reconciler then runs without a JVM, locally and against ADLS later, and the Spark checksum was already
  proven equal to the generator's in WU-05. `AUDIT.RECONCILIATION` is created by the reconciler
  (`create table if not exists`) rather than by dbt or Terraform, so its rows survive `dbt build --full-refresh`.
  Reconciliation covers transactions, the only table with business dates in the mart.

## Open facts carried to PLAN-002

Synapse deletion-vector default and Java version; Delta-based Iceberg tables on a trial account. Taken up by
`plan-002.md` (PLAN-002).
