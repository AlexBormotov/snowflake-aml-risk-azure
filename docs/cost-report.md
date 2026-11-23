# Run cost report (WU-13)

One session: `make up && make demo && make down` with `SCALE=small`. Estimates are from the research record
(`docs/research/2026-11-06-azure-slice.md`, Azure Retail Prices API, `westeurope`, USD). The measured columns are
filled from the live window: wall times from the `make demo` summary, cost from Azure Cost Management for the session
resource group (cost data arrives within 8-24 hours) and from Snowflake's `METERING_HISTORY`.

## Cost per session

| Item | Basis | Estimate | Measured |
|---|---|---|---|
| Synapse Spark pool, 3 x Small | $1.85 per running hour (12 vCores x $0.15456); runs during the job plus 5 idle minutes | $0.30-0.60 | |
| ADF | Copy at $0.25 per DIU-hour, 3 copies; $1 per 1,000 orchestration runs | under $0.10 | |
| ADLS Gen2, LRS | a few MB for under an hour | under $0.01 | |
| Azure SQL free offer | 100,000 vCore seconds per month free; auto-pause | $0 | |
| Logic App auto-destroy | first 4,000 built-in actions free | $0 | |
| Snowflake XS warehouse | 1 credit per hour, 60 s auto-suspend; refresh, dbt build, reconcile | 0.1-0.3 credits | |
| **Total** | target $3-6, ceiling $12 (AGENTS.md) | **under $1** | |

## Wall time per step

| Step | Measured |
|---|---|
| `make up` (Synapse workspace and pool created first) | |
| generate | |
| clear lake | |
| seed source (CDC capture every 20 s on Azure SQL) | |
| adf ingest | |
| spark merge (cold start "typically ~3 minutes") | |
| refresh silver | |
| dbt build | |
| reconcile | |
| `make down` until the leftover check passes | |
