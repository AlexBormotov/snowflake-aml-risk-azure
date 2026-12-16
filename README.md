# Customer Risk 360 / AML on Azure and Snowflake

A data platform for a fintech compliance team: core banking changes travel from Azure SQL through a Delta lake into a
Data Vault in Snowflake, and every daily total in the mart matches the source **to the cent**. Late corrections land
on the right business date, customer history is kept, PII is masked by role, and the cloud environment deletes itself
if someone forgets to.

All data is synthetic: a seeded generator plants mule (money-laundering) networks with ground-truth labels.

| | |
|---|---|
| Ingestion | Azure SQL with CDC, Azure Data Factory (metadata-driven), an explicit LSN watermark |
| Lake | ADLS Gen2, Synapse Spark 3.5, Delta Lake: idempotent `MERGE`, schema drift, deletes as tombstones |
| Warehouse | Snowflake reading Delta through Iceberg tables, dbt with Data Vault 2.0 (`automate_dv`), PIT table, marts |
| Governance | tag-based masking, row access policies, five roles, a reconciliation audit table |
| Platform | Terraform (`azurerm`, `azapi`, `snowflake`), one dev container, every step a `make` target |

## Status

| Part | State | Evidence |
|---|---|---|
| Vertical slice on local stand-ins: generator, CDC, Spark, Delta, Data Vault, mart, reconciliation | **working** | `make test`, `make demo-local`, `make reconcile` ([results](#results)) |
| Azure foundation: state storage, free-tier source database, budget, auto-destroy | **deployed** | [screenshots](#cost-safety-net) and `make bootstrap-test` |
| Azure session (Data Factory, Synapse, lake) and Snowflake | **code complete, live run in progress** | `infra/session`, `infra/snowflake`, `terraform test`; [live checklist](docs/live-window.md) |
| More sources, graph features, Power BI, CI | **planned** | [Roadmap](#roadmap) |

## Architecture

```mermaid
flowchart LR
  gen["Seeded generator<br/>customers, accounts,<br/>transactions, mule networks"]

  subgraph azure["Azure, Sweden Central"]
    sql[("Azure SQL<br/>CDC + LSN watermark")]
    adf["Data Factory<br/>metadata-driven copy"]
    bronze[("ADLS Gen2<br/>bronze, Parquet")]
    spark["Synapse Spark<br/>idempotent MERGE"]
    silver[("ADLS Gen2<br/>silver, Delta")]
    reaper["Logic App<br/>deletes expired sessions"]
  end

  subgraph snow["Snowflake"]
    ice["Iceberg tables<br/>over the Delta log"]
    vault["Data Vault 2.0<br/>hubs, links, satellites, PIT"]
    mart["Mart<br/>masking + row access"]
    audit[("AUDIT.RECONCILIATION")]
  end

  gen --> sql --> adf --> bronze --> spark --> silver --> ice --> vault --> mart
  sql -. totals .-> audit
  silver -. totals .-> audit
  mart -. totals .-> audit
```

Without a cloud account the same code runs on stand-ins: SQL Server 2022 for Azure SQL, local Spark for Synapse,
Postgres for Snowflake. Only the endpoints change; the Spark job, the CDC T-SQL and the dbt models are the same files.

## Problems it solves

| Problem | How | Proved by |
|---|---|---|
| Reports that do not match the source | row count, sum in integer minor units and a key checksum per business date, compared at source, silver and mart; a mismatch fails the run and names the first layer that differs | [`reconcile.py`](reconcile/reconcile.py), [`test_reconcile.py`](tests/reconcile/test_reconcile.py) |
| Replayed or repeated batches | a change applies only if its LSN is newer than the row's, so a replay is a no-op | [`bronze_to_silver.py`](spark_jobs/bronze_to_silver.py), [`test_bronze_to_silver.py`](tests/spark/test_bronze_to_silver.py) |
| A new column in the source | the CDC capture instance is rotated and Delta evolves the schema, with no code change | [`etl.sql`](source_db/sql/etl.sql), [`test_cdc_ingestion.py`](tests/source_db/test_cdc_ingestion.py) |
| Backdated corrections | the mart changes only on the corrected booking date | [dbt test](dbt/tests/mart_backdated_correction_changes_only_its_date.sql) |
| Customer history (SCD2) | satellites keep every version; the mart shows the segment valid on the booking date | [dbt test](dbt/tests/mart_segment_is_as_of_booking_date.sql) |
| PII exposed when a table is rebuilt | policies are attached by tag after every dbt build, and readers get access only after that | [ADR 0003](docs/adr/0003-tag-based-masking-and-row-access.md) |

## Results

Local run on 2026-12-16 with `SCALE=small` and `SEED=42`: one snapshot and three CDC batches on a laptop, with Spark
for Synapse and Postgres for Snowflake.

| Measure | Result |
|---|---|
| Source after the last batch | 10,150 customers, 20,233 accounts, 502,459 live transactions (138 deleted ones kept as tombstones) |
| Reconciliation | 404 of 404 checks match: 202 business dates, source to silver and silver to mart |
| dbt | 59 of 59 steps pass in the last batch: 16 models and 43 data tests |
| Mart | 881,440 rows, one per account and booking date |
| Automated tests | 48 Python tests pass, 4 wait for the live Snowflake run; 16 Terraform tests pass |
| Wall time | 3 min 21 s for `make demo-local` |

Cloud figures (session cost, Spark cold start, time per step) go into the [cost report](docs/cost-report.md) after the
live run. The estimate is under $1 per session.

## Cost safety net

A cloud session is meant to live for 30 minutes and cost at most $12. Three controls enforce it, all deployed and
checked live:

- **Auto-destroy.** A Logic App runs every 5 minutes and deletes session resource groups whose `expires_at` tag has
  passed. `make bootstrap-test` creates an expired group and waits for it to disappear; a second group without the
  session tag has to survive.
- **Budget.** Alerts at $6 and $12 of actual cost, and at $12 of forecast cost.
- **Free when idle.** The source database uses the Azure SQL free offer: it pauses itself, and overage billing is off.

![The Logic App run that deleted an expired resource group](docs/screenshots/azure-05-auto-destroy-deleted-expired-group.png)

![The monthly budget and its alerts](docs/screenshots/azure-06-budget.png)

![The free-tier serverless source database, paused, with overage billing disabled](docs/screenshots/azure-07-source-database-free-tier.png)

## Run it

Needs Docker, GNU Make and, on Windows, Git Bash. No cloud account:

```bash
make lint test      # ruff, terraform fmt/validate/test, pytest on Spark, SQL Server and Postgres
make demo-local     # generate, merge CDC batches into Delta, build the vault and the mart
make reconcile      # source = silver = mart, per business date
```

With Azure and Snowflake accounts (variables are listed in [`.env.example`](.env.example)):

```bash
make az-login bootstrap   # once: state storage, budget, auto-destroy, source database
make up                   # session: lake, Data Factory, Synapse; expires in 30 minutes
make demo                 # the full pipeline
make down                 # destroy the session and fail if anything billable is left
```

## Design decisions

- [ADR 0001](docs/adr/0001-delta-to-snowflake-via-iceberg.md): Snowflake reads Delta silver in place through Iceberg
  tables instead of copying it.
- [ADR 0002](docs/adr/0002-cdc-with-explicit-lsn-watermark.md): the CDC watermark lives in the source database, so a
  failed copy repeats its window and the whole sequence can be tested locally.
- [ADR 0003](docs/adr/0003-tag-based-masking-and-row-access.md): masking by tag and row access by segment, re-attached
  after every build.

## Repository

| Path | Contents |
|---|---|
| `generator/` | seeded core banking source: SCD2 changes, late corrections, deletes, labelled mule networks |
| `source_db/` | CDC schema, watermark procedures, seeding |
| `spark_jobs/` | bronze to silver, the same code locally and on Synapse |
| `dbt/` | staging, Data Vault, business vault, mart, tests |
| `reconcile/` | three-way reconciliation and the audit table |
| `infra/` | Terraform: `bootstrap` (persistent), `session` (ephemeral), `snowflake` (roles, policies, warehouse) |
| `docs/` | ADRs, research notes, cost report, live checklist |

The project is built spec-first with AI coding agents under human approval: [`intent.md`](intent.md) sets the
acceptance criteria, [`spec.md`](spec.md) the work units, and [`plan.md`](plan.md) and [`plan-002.md`](plan-002.md)
the approach, with every deviation recorded.

## Roadmap

1. Finish the live run on Azure and Snowflake; publish the measured cost and a 3-minute demo video.
2. Four more sources: ISO 20022 camt.053 XML, card settlement CSV, KYC JSON events, ECB exchange rates.
3. Graph features in Neo4j (connected components, PageRank, shortest path to a sanctioned entity), scored against the
   planted mule networks.
4. Great Expectations on input files, Dagster orchestration, Azure DevOps CI with dbt slim builds, a Power BI report.
