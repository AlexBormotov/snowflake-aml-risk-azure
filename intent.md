---
id: INT-001
title: Customer Risk 360 / AML on Azure + Snowflake
owner: repository owner
status: approved by owner on 2026-11-04
review_date: 2026-12-04
---

# INT-001: Customer Risk 360 / AML on Azure + Snowflake

## Outcome

A fintech compliance team gets one view of each customer assembled from heterogeneous systems, can find linked
accounts and mule (drop) networks, and receives reports that reconcile with the source systems to the cent.

Who wants it: the repository owner, as a Senior Data Engineer portfolio piece. The reader is a recruiter or hiring
engineer who will not run anything, so the evidence (README, ADRs, cost report, demo video) is part of the outcome.

## Acceptance criteria

- **AC-01 Run contract.** From a clean checkout with a filled `.env`, `make up`, `make demo` and `make down` bring
  the environment up, run the full pipeline on synthetic data and tear it down. After `make down` no billable Azure
  resource outside the persistent set (AC-03) remains, checked by a script.
- **AC-02 Session cost.** One 15-30 minute session costs at most $12 (target $3-6), measured from Azure Cost
  Management and Snowflake metering and published in `docs/cost-report.md`.
- **AC-03 Persistent set.** Only resources that are free or cost cents when idle persist between sessions: the
  Snowflake account, Terraform state storage, the auto-destroy Logic App, the budget, and the Azure SQL free-offer
  database.
- **AC-04 Safety net.** A budget alert fires at $12. Every ephemeral Azure resource lives in one resource group
  tagged `expires_at` (default `make up` + 30 min, `make extend` adds 30 min); the group is deleted within 15 minutes
  of expiry without the laptop being online.
- **AC-05 Synthetic sources.** A seeded generator produces all five sources with volume set by `SCALE`
  (`small` default: about 10k customers, 500k transactions, 200 planted mule networks with ground-truth labels):
  Azure SQL core banking with CDC, ISO 20022 camt.053 XML, settlement CSV, KYC JSON events, ECB FX rates REST API.
  The same seed yields the same data.
- **AC-06 Metadata-driven ingestion.** ADF lands every source in ADLS Gen2. Adding a source table is a row in a
  control table, not a pipeline change. Azure SQL changes are read through CDC net-change functions with an LSN
  watermark; replaying a window produces no duplicates.
- **AC-07 Delta bronze/silver.** Synapse Spark writes Delta bronze and silver. A new column injected into a source
  arrives in silver without a code change. Re-running a batch leaves silver row counts and checksums unchanged
  (idempotent MERGE).
- **AC-08 Snowflake reads Delta.** Snowflake reads silver through Delta-based Iceberg tables, refreshed explicitly
  before dbt runs; nothing polls storage between sessions.
- **AC-09 Data Vault and marts.** dbt builds Data Vault 2.0 (hubs, links, satellites) and marts. Satellites keep
  SCD2 history; a backdated correction produces the correct as-of result in the mart.
- **AC-10 Multi-currency.** Amounts convert to EUR at the ECB rate of the transaction date; a day without a rate
  uses the last published rate. The rule is tested.
- **AC-11 Reconciliation.** Per source and business date, row count and amount sum in the source equal the mart to
  the cent. A mismatch fails the run and is written to an audit table with both values.
- **AC-12 PII protection.** Masking policies hide PII from roles without the PII privilege; a row access policy
  limits an analyst role to its assigned segment. Both are proven by tests that query as each role.
- **AC-13 Data quality.** Great Expectations validates input files and quarantines a failing file without stopping
  other sources; dbt tests run on every model build.
- **AC-14 Graph features.** Neo4j with GDS on ACI loads accounts, devices, addresses and transfers; computes weakly
  connected components, PageRank and shortest path to a sanctioned entity; writes the results back to Snowflake as
  features. Against the ground-truth labels at `SCALE=small`, accounts flagged by the graph features reach recall
  of at least 0.90 and precision of at least 0.70 for planted mule accounts; both values are reported per run.
- **AC-15 Orchestration.** ADF orchestrates ingestion; Dagster (asset-based, local) orchestrates dbt, Great
  Expectations and the graph load.
- **AC-16 Infrastructure as code.** All Azure and Snowflake resources (roles, warehouses, resource monitors,
  masking and row access policies) are created by Terraform with the `azurerm` and `snowflake` providers. The
  warehouse is XS with 60 s auto-suspend under a resource monitor.
- **AC-17 CI.** An Azure DevOps pipeline, building from the GitHub repository, runs on each pull request: lint,
  `terraform validate` and `plan`, and dbt slim CI on a zero-copy clone that is dropped afterwards.
- **AC-18 BI.** A Power BI report in PBIP format is committed and reads the Snowflake marts; screenshots are in
  the README.
- **AC-19 Packaging.** The README (English) contains an architecture diagram, 3-5 ADRs in `docs/adr/`, the cost
  report and a link to a 3-minute demo video. Everything committed is in English, code and comments included.

## Delivery order

1. Vertical slice: Azure SQL CDC -> ADF -> ADLS -> Spark/Delta -> Snowflake -> dbt Data Vault -> mart ->
   reconciliation. Parts that do not need Azure (generator, dbt, Great Expectations, Dagster, Snowflake Terraform)
   are built and tested first, so the 30-day Azure credit is spent on runs, not on waiting.
2. Remaining sources, graph, Power BI, CI, packaging: each a separate `spec.md`.

## Out of scope

- Real or production data; production SLAs, HA and disaster recovery.
- Streaming or real-time ingestion.
- Publishing to Power BI Service (needs Pro or a Microsoft 365 tenant).
- Cloud-hosted Dagster; Azure Container Registry; Databricks; Microsoft Fabric.
- Training a risk model: graph metrics are delivered as features only.
- Environments other than one dev environment and per-PR clones.

## Settled decisions (each becomes an ADR or a spec constraint)

- Snowflake trial: Enterprise edition, Azure West Europe, same region as ADLS. Enterprise is required for masking
  and row access policies; after the trial it is billed on demand, with no subscription.
- Snowflake reads Delta through Delta-based Iceberg tables, not external tables (preview, to be deprecated, no
  deletion vectors) and not `COPY INTO` from Parquet (ignores the Delta log, so deleted rows reappear).
- CDC through ADF Copy activity over `cdc.fn_cdc_get_net_changes_*` with an LSN watermark, not the ADF CDC resource
  (preview, bills four data-flow vCores).
- Synapse Spark stays as the brief requires. A smoke test right after Azure sign-up checks the Spark vCore quota
  and CDC on the free-offer database; if the quota is zero, the subscription is upgraded to pay-as-you-go. The
  pool starts in parallel with other provisioning to hide its cold start.
- Neo4j Community with GDS runs on ACI from the public Docker Hub image.
- Terraform state in Azure Blob Storage, created by a separate `infra/bootstrap` stack together with the
  auto-destroy Logic App and the budget.
- Public GitHub repository; private Azure DevOps project builds from it.

## Risks

- Synapse Spark cold start: about 2-3 minutes per vendor docs, 10-20 minutes in user reports. Measured and
  reported in the cost report. A slow cold start can consume most of the 30-minute TTL; `make demo` warns when
  less than 10 minutes remain, so `make extend` is run before the group expires mid-run.
- Free-account Spark vCore quota unconfirmed; may force an early upgrade to pay-as-you-go.
- Delta column mapping relies on Parquet field IDs, which Snowflake's Delta-based Iceberg tables do not list as
  supported; silver tables avoid column mapping until tested.
