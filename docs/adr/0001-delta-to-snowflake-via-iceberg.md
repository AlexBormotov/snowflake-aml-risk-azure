---
status: proposed
---

# Snowflake reads Delta silver through Iceberg tables, not a copy

**Context.** Silver is Delta Lake written by Synapse Spark in a session lake that is deleted after every run, and
dbt builds the vault in Snowflake. Copying silver into Snowflake (`COPY INTO`, the interim WU-06 loader) duplicates
storage and adds a load step that can drift from the lake; reading the lake means Snowflake must understand Delta.

**Decision.** Snowflake reads silver in place with Delta Direct: a persistent external volume (`AML_LAKE`,
read-only) and catalog integration (`AML_DELTA`, `TABLE_FORMAT = DELTA`) owned by `infra/snowflake`, so Azure consent
for Snowflake's app is given once. Each `make demo` replaces `SILVER.<T>_DELTA` over the new Delta log and a view
`SILVER.<T>` that quotes each column's exact name, because the case behaviour of unquoted references on Delta-based
Iceberg tables is not documented. Spark writes silver with deletion vectors off. dbt switches source with the
variable `silver_source` (`raw` or `iceberg`); the models do not change.

**Consequences.** The lake account keeps one fixed name across sessions so the volume URL stays valid; tables are
refreshed explicitly (`auto_refresh = false`), so a demo step owns freshness. Delta features Snowflake cannot read
(row tracking, change data files, column mapping by id) are off-limits for silver. Policies stay on the mart tables:
policies on Delta-based Iceberg tables are unverified. Measured in the live window: refresh time per table
(_to fill_).

## Considered options

- Load silver into native tables (`COPY INTO`): kept as `silver_source: raw` for the local slice, rejected for Azure
  because it adds a copy per session.
- Create the Iceberg tables in Terraform (`snowflake_iceberg_table_from_delta_files`): preview resource, and the
  Delta log only exists after the Spark step, which runs after `make up`.
- Volume per session: consent can take an hour to propagate, longer than a 30-minute session.
