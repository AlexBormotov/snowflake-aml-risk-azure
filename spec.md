---
id: SPEC-001
title: Vertical slice - core banking CDC to reconciled mart
requirement: INT-001
owner: repository owner
status: approved by owner on 2026-11-05
review_date: 2026-12-04
---

# SPEC-001: Vertical slice - core banking CDC to reconciled mart

One source (Azure SQL core banking) through every layer:
CDC -> ADF -> ADLS Gen2 -> Synapse Spark / Delta -> Snowflake (Delta-based Iceberg) -> dbt Data Vault -> mart ->
reconciliation. It proves the joints between services, provisioning time and session cost before breadth is added.

## Acceptance criteria from INT-001

Copied verbatim. The column on the right states what part this spec delivers; the rest belongs to later specs.

| Id | Criterion (verbatim in `intent.md`) | Delivered here |
|---|---|---|
| AC-01 | Run contract | in full, for the slice |
| AC-02 | Session cost | measured for the slice, draft `docs/cost-report.md` |
| AC-03 | Persistent set | in full |
| AC-04 | Safety net | in full |
| AC-05 | Synthetic sources | Azure SQL core banking only, including planted mule networks and labels |
| AC-06 | Metadata-driven ingestion | in full, for Azure SQL tables |
| AC-07 | Delta bronze/silver | in full, for Azure SQL tables |
| AC-08 | Snowflake reads Delta | in full |
| AC-09 | Data Vault and marts | in full, for customers, accounts, transactions |
| AC-11 | Reconciliation | in full, for Azure SQL |
| AC-12 | PII protection | in full |
| AC-16 | Infrastructure as code | in full, for the slice's resources |

Not in this spec: AC-10, AC-13, AC-14, AC-15, AC-17, AC-18, AC-19.

## Settled design for the slice

- **Data Vault:** `automate_dv`. Hubs `customer`, `account`, `transaction`; links `customer_account`,
  `account_transaction`; satellites with SCD2 history; a PIT table on `customer` for as-of queries.
- **Mart:** `mart_customer_account_daily`, daily turnover per customer and account in the original currency.
  Conversion to EUR arrives with the ECB source.
- **SCD2 case:** a customer changes address or segment. **Late correction case:** a backdated update of a
  transaction amount, delivered through CDC.
- **Money:** integer minor units (`amount_minor`, `currency`) from silver to the mart; no floating point.
- **Roles:** `LOADER`, `TRANSFORMER`, `AML_INVESTIGATOR` (PII, all segments), `AML_ANALYST` (PII masked, rows
  filtered by segment `RETAIL` / `SME` through a mapping table), `BI_READER` (PII masked, aggregate marts only).
  Masking is tag-based: a policy on tag `PII`, not per column.
- **Reconciliation:** per source and business date, `row_count`, `sum(amount_minor)` and an order-independent key
  checksum (sum of key hashes), captured at three points: source control totals taken in the same transaction as
  the extraction, silver, and the mart. Results go to an audit table; any mismatch exits non-zero and names the
  first layer that differs.
- **Development without Azure:** Spark code runs locally (`pyspark` + `delta-spark`) and on Synapse unchanged. Until
  Azure exists, dbt reads interim raw tables loaded from local silver with `PUT` + `COPY INTO` (dev profile only).
  One dbt variable switches the source to the Iceberg tables; models do not change.
- **Toolchain:** Python 3.12 through `uv` (exact minor version aligned with the Synapse 3.5 runtime in `plan.md`),
  Docker, GNU Make run from Git Bash, `.gitattributes` with `eol=lf`.

## Work units

Routing: **agent** unless stated. Verification of claim: not applicable for all units (new work under INT-001).

### WU-01 Repository tooling
- Blocked by: none.
- Scope: `pyproject.toml` (uv, Python 3.12), `Makefile` with `lint` and `test`, `.gitattributes`, `.env.example`.
- Seam: `make lint test`.
- Done when: on a clean clone, `make lint test` exits 0, and CI-style invocation is the same command.

### WU-02 Core banking generator
- Blocked by: WU-01.
- Scope: seeded generator for `customers`, `accounts`, `transactions` at `SCALE` small/medium/large, with planted
  mule networks and a ground-truth label file; change batches containing SCD2 changes, backdated corrections and
  deletes.
- Seam: `make test` (generator tests).
- Done when: the same seed yields byte-identical output; `small` counts are within 5% of 10k customers and 500k
  transactions; 200 labelled networks exist; each change batch contains at least one SCD2 change, one backdated
  correction and one delete.

### WU-03 Snowflake account (person)
- Blocked by: none.
- Routing: **person**, external access. Create the trial account (Enterprise, Azure West Europe) and a key-pair
  user for Terraform; put the identifiers in the local `.env`.
- Done when: `snowsql` or the Python connector authenticates with the key pair.

### WU-04 Snowflake Terraform
- Blocked by: WU-01, WU-03.
- Scope: database, schemas, XS warehouse with 60 s auto-suspend, resource monitor, the five roles, tag `PII` with
  its masking policy, the row access policy and its mapping table.
- Seam: `make sf-test` (runs `terraform apply` then role tests).
- Done when: as `AML_INVESTIGATOR` a PII column reads in clear; as `AML_ANALYST` and `BI_READER` it reads masked;
  `AML_ANALYST` mapped to `RETAIL` sees zero `SME` rows; the warehouse shows `AUTO_SUSPEND = 60` under the monitor.

### WU-05 Spark bronze to silver
- Blocked by: WU-02.
- Scope: CDC change rows (bronze) merged into Delta silver; schema drift through schema evolution; deletes applied;
  amounts in minor units. No Delta column mapping.
- Seam: `make test` (pytest on local Spark).
- Done when: applying the same batch twice leaves silver row counts and key checksum unchanged; a column added to
  the source appears in silver without a code change; a CDC delete removes the row from the current view.

### WU-06 Interim loader (dev only)
- Blocked by: WU-04, WU-05.
- Scope: load local silver into Snowflake raw tables with `PUT` + `COPY INTO`.
- Seam: `make load-dev`.
- Done when: row counts and amount sums in Snowflake equal local silver.

### WU-07 dbt Data Vault and mart
- Blocked by: WU-06.
- Scope: staging, hubs, links, satellites, PIT, `mart_customer_account_daily`, dbt tests; source switch variable.
- Seam: `make dbt-build`.
- Done when: `dbt build` passes; a test proves the customer satellite holds both versions after an SCD2 change; a
  test proves the mart reflects a backdated correction for the affected date and leaves other dates unchanged.

### WU-08 Reconciliation
- Blocked by: WU-07.
- Scope: control totals capture, audit table, comparison across source, silver and mart.
- Seam: `make reconcile`.
- Done when: on clean data it exits 0 with all audit rows matching; negative control: one cent altered in the mart
  makes it exit non-zero and the audit row names the mart as the first differing layer.

### WU-09 Azure account and smoke test (person, then agent)
- Blocked by: WU-08 (Azure is registered only when the local slice works).
- Routing: **person** for sign-up (card, identity); agent writes the smoke test.
- Done when: a 3 x Small Spark pool runs a trivial job (quota confirmed, cold start time recorded), and CDC is
  enabled on the free-offer Azure SQL database. If either fails, the fallback in `intent.md` applies and is
  recorded in `plan.md`.

### WU-10 Azure bootstrap
- Blocked by: WU-09.
- Scope: `infra/bootstrap` with local state: state storage account, auto-destroy Logic App, $12 budget alert, the
  free-offer Azure SQL database.
- Seam: `make bootstrap-test`.
- Done when: a test resource group tagged with a past `expires_at` is deleted within 15 minutes; the budget exists
  with a $12 threshold.

### WU-11 Session infrastructure and run contract
- Blocked by: WU-10.
- Scope: `infra/session` (resource group with `expires_at`, ADLS Gen2, Synapse workspace and pool, ADF, Snowflake
  external volume and Iceberg tables); `make up`, `make extend`, `make down`; the leftover-resource check script.
- Seam: `make up && make down`.
- Done when: `make up` sets `expires_at` to now + 30 min, `make extend` adds 30 min, and after `make down` the check
  script finds no billable resource outside the persistent set.

### WU-12 ADF CDC ingestion
- Blocked by: WU-11.
- Scope: control table listing source tables, metadata-driven pipeline reading `cdc.fn_cdc_get_net_changes_*`, LSN
  watermark, landing in bronze.
- Seam: `make demo` ingestion step.
- Done when: a second run with no source changes lands zero rows; replaying a past LSN window and merging it again
  produces no duplicates in silver; adding a table is one control-table row.

### WU-13 End-to-end slice and cost
- Blocked by: WU-12.
- Scope: Synapse runs the WU-05 code; dbt switches to Iceberg sources; `make demo` runs generate, ingest, Spark,
  refresh, dbt, reconcile; `make demo` warns when less than 10 minutes of TTL remain.
- Seam: `make up && make demo && make down`.
- Done when: the full sequence passes on `SCALE=small` within one session; `docs/cost-report.md` records Azure and
  Snowflake cost, Spark cold start and wall time per step.

### WU-14 ADRs for the slice
- Blocked by: WU-13 (they cite measured numbers).
- Routing: agent drafts, **person** approves (decision records are the owner's).
- Scope: ADR-001 Delta to Snowflake via Delta-based Iceberg tables; ADR-002 CDC with an explicit LSN watermark;
  ADR-003 tag-based masking and row access policies.
- Done when: each ADR has context, decision and consequences, with the alternatives rejected and why.

## Out of scope for this spec

Other four sources, FX conversion, Great Expectations, Neo4j and graph features, Dagster, Power BI, Azure DevOps CI,
README packaging and demo video.

## To verify in plan.md

- `automate_dv` current version and compatibility with the dbt version chosen.
- Python and Delta versions in the Synapse 3.5 runtime; whether it writes deletion vectors by default.
- Whether Delta-based Iceberg tables work on a trial account.
