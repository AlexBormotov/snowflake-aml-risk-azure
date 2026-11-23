---
status: proposed
---

# CDC ingestion with an explicit LSN watermark in the source database

**Context.** Core banking changes arrive through SQL Server CDC on Azure SQL, landed by ADF into bronze. ADF's own
CDC resources and tumbling-window watermarks keep state inside the factory, which is deleted with every session, and
cannot be run or tested locally.

**Decision.** The watermark lives in the source database: `etl.cdc_tables` holds one row per table (capture
instance, last LSN, last window id), `etl.open_window` returns the next LSN range and `etl.commit_window` moves the
watermark only after the window's Parquet file has landed. The net-changes query and procedures are T-SQL in
`source_db/sql/`; the ADF pipeline renders the same file, and the local stand-in runs the same sequence against SQL
Server 2022 in Docker. A watermark below the capture instance's minimum LSN fails the run; a new column is picked
up by rotating the capture instance, with the switch point computed by `open_window`.

**Consequences.** A failed copy repeats its window, so the Spark MERGE must be idempotent: it applies a change only
when its LSN is newer than the row's, and keeps deletes as tombstones. Adding a table is one control-table row, not
a pipeline change. The pipeline identity needs `select` and `execute` on the source database, and capture on Azure
SQL runs on its own scheduler every 20 seconds, so seeding waits for capture. Measured in the live window: rows per
window and ADF copy duration (_to fill_).

## Considered options

- ADF native CDC or a tumbling-window trigger: state in the factory, lost with the session, not testable locally.
- Change tracking instead of CDC: no before-images and no net changes per LSN range.
