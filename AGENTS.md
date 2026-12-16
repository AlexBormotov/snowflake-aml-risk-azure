# AGENTS.md

Vendor-neutral working agreement for every agent in this repository. `CLAUDE.md` only wires this file in.

## What this repository is

Portfolio pet project for a Senior Data Engineer: **Customer Risk 360 / AML for a fintech** on Azure + Snowflake.
Source of requirements: `intent.md` once approved. `TASK.md` (original brief), `GRILL.md` (decision interview) and
`ai-factory-kit/` (method reference) may exist locally; they are git-ignored, not part of the product, and never edited by agents.

Business goal: a single customer view across heterogeneous systems, detection of linked accounts and mule
(drop) networks, reporting that reconciles with sources to the cent.

## State

The local slice works; the live Azure and Snowflake run is in progress (`docs/live-window.md`). Work follows the approval chain below; nothing is implemented ahead of an approved `plan.md`.

## Approval chain (ai-factory-kit `10-repo-standard.md`)

1. `intent.md`: outcome, acceptance criteria with stable ids, out of scope. Approved by the owner.
2. `spec.md`: bounded tasks with checkable completion conditions (G1). Approved by the owner.
3. `plan.md`: per approach, files touched, invariants, the check that goes red, how it is reversed (G6). Approved by the owner.

If implementation finds a fact in `plan.md` false, or touches a file outside the approved set: stop, record the
evidence in `plan.md`, return it for approval. Acceptance criteria are copied into work units verbatim, with ids.

## Target architecture

Sources (deliberately heterogeneous): Azure SQL serverless core banking with CDC; ISO 20022 camt.053 XML;
processor settlement CSV; KYC JSON events; ECB FX rates REST API. All data synthetic, volume set by a parameter.

```
ADF (metadata-driven) -> ADLS Gen2 -> Synapse Spark -> Delta bronze/silver (schema drift, MERGE)
  -> Snowflake reads Delta -> dbt: Data Vault 2.0 + marts -> Power BI (PBIP in git)
Graph: Neo4j on ACI (alt: Cosmos DB Gremlin) -> connected components, PageRank, shortest path to sanctioned entity
  -> features written back to Snowflake
Quality: Great Expectations on input files, dbt tests on models, source <-> mart checksum reconciliation
Orchestration: ADF for ingestion; Dagster (asset-based) for dbt, GE, graph load
IaC/CI: Terraform (azurerm + snowflake providers: roles, warehouses, resource monitors, masking policies),
  Azure DevOps Pipelines, dbt slim CI on a zero-copy clone per PR
```

Problems the project must visibly solve: format heterogeneity and schema drift; SCD2 and late corrections;
PII masking and row access policies; multi-currency; auditability and reconciliation.

## Hard constraints

- Run contract: `make up` -> `make demo` (generator + load) -> `make down`. CI runs the same Make targets a person runs.
- Session of 15-30 min costs at most $12 (target $3-6): Snowflake XS with 60 s auto-suspend, Synapse Spark auto-pause.
- Persistent resources only if free when idle: Snowflake account, Terraform state storage, registry images.
- Safety net: budget alert at $10-12 and auto-destroy on a timer. Never leave billable Azure resources running.
- Prices, trials and service availability change: verify against vendor docs before relying on them.
- Synthetic data only. No secrets in git; every variable listed in `.env.example` without values.
- Deliverables for a reader who will not run anything: README with architecture diagram, 3-5 ADRs, run cost report, 3-minute demo video.

## Rule sets

Installed in `.agents/skills/` (`.claude/skills` is a symlink to it; never make it a copy). Name the level of
work first, then use the matching set: `grilling` for plans, `domain-modeling` for `GLOSSARY.md` and ADRs
(`docs/adr/`), `simplicity-ladder` before each change, `diagnosing-bugs` for hard bugs, `cherny-workflow` per session.
