# Research: Azure phase of the slice (2026-11-06)

All sources read on 2026-11-06. UNVERIFIED means no official source confirmed it. Prices are USD, `westeurope`,
from the Azure Retail Prices API (`prices.azure.com`); the public Synapse pricing page showed placeholders.

## 1. Terraform providers

- `hashicorp/azurerm` 5.13.0 (2026-11-05), latest without pre-release mark. Minimum Terraform version for 5.x is not
  stated; the README recommends the latest Terraform Core. https://github.com/hashicorp/terraform-provider-azurerm/releases
- `Azure/azapi` 2.13.0 (2026-09-28), `hashicorp/azuread` 3.10.0 (2026-09-24), `hashicorp/random` 3.9.1
  (2026-09-11). Registry API `registry.terraform.io/v1/providers/<ns>/<name>`.
- `snowflakedb/snowflake` 2.23.0 (2026-11-05) changes `allow_writes` on external volumes (removing it from config
  now sets TRUE). 2.22.1 stays locked; it has stable `snowflake_external_volume` and
  `snowflake_catalog_integration_object_storage` (`table_format = "DELTA"`). The Iceberg-from-Delta table resource
  `snowflake_iceberg_table_from_delta_files` is preview (`preview_features_enabled`).
  https://github.com/snowflakedb/terraform-provider-snowflake/blob/v2.22.1/docs/index.md

## 2. Azure SQL Database free offer and CDC

- `azurerm_mssql_database` 5.13.0 has no `use_free_limit` / `free_limit_exhaustion_behavior`; issue #23438 and PR
  #32055 are open. ARM properties `useFreeLimit`, `freeLimitExhaustionBehavior` (`AutoPause` | `BillOverUsage`).
  https://github.com/hashicorp/terraform-provider-azurerm/issues/23438
- Limits per database per month: 100,000 vCore seconds, 32 GB data, 32 GB backup; up to 10 free databases per
  subscription; only a new database can be free; auto-pause delay fixed at 15 minutes; `BillOverUsage` cannot be
  reverted to `AutoPause`. Serverless General Purpose Gen5 (CLI `--use-free-limit true`).
  https://learn.microsoft.com/en-us/azure/azure-sql/database/free-tier,
  https://learn.microsoft.com/en-us/azure/azure-sql/database/free-tier-faq
- CDC is supported on any vCore tier; capture runs on a built-in scheduler (not SQL Agent) every 20 s, cleanup
  hourly, neither configurable. "If a serverless database has CDC enabled and is in a paused state, CDC doesn't
  run. The CDC scan will not affect the autopause feature." CDC disables aggressive log truncation. CDC on the free
  offer specifically: not excluded, not stated (medium confidence).
  https://learn.microsoft.com/en-us/azure/azure-sql/database/change-data-capture-overview

## 3. Synapse Spark 3.5

- GA since 2025-10-13; LTS from 2027-11-01; end of support 2028-10-31.
  https://learn.microsoft.com/en-us/azure/synapse-analytics/spark/apache-spark-version-support
- Versions: Learn table says Java 17; runtime release notes (2026-09-15) say Spark 3.5.5, Java 11.0.32.1, Scala
  2.12.18, Python 3.11.11, Delta 3.2.1. Same conflict as in the 2026-11-05 record; release notes treated as
  authoritative, confirmed live. https://github.com/microsoft/synapse-spark-runtime/tree/main/Synapse/spark3.5
- Deletion-vector default on Synapse: UNVERIFIED. Silver sets `delta.enableDeletionVectors = false` explicitly
  (WU-05).
- Pool: smallest node Small (4 vCores, 32 GB), minimum 3 nodes; azurerm `spark_version` accepts `"3.5"`;
  `auto_pause.delay_in_minutes` 5-10080. https://learn.microsoft.com/en-us/azure/synapse-analytics/spark/apache-spark-pool-configurations
- Price Memory Optimized $0.15456 per vCore-hour: 3 x Small (12 vCores) about $1.85 per hour.
- Cold start "typically ~3 minutes". https://learn.microsoft.com/en-us/azure/synapse-analytics/spark/apache-spark-concepts
- Free-trial Spark vCore quota: not documented. Forum answers say free trial subscriptions cannot request quota
  increases; one report of a 0-core limit. UNVERIFIED, low confidence. https://learn.microsoft.com/en-us/answers/questions/1338179/

## 4. Data Factory

- `azurerm_data_factory_pipeline` (`activities_json`, `parameters`, `variables`); Azure SQL linked service with
  `use_managed_identity`; ADLS Gen2 linked service (`url`, `use_managed_identity`);
  `azurerm_data_factory_dataset_parquet` with `azure_blob_fs_location`.
- A Copy source query on `cdc.fn_cdc_get_net_changes_<instance>(@from_lsn, @to_lsn, 'all')` built from pipeline
  values is the documented pattern (Lookup, If, Copy).
  https://learn.microsoft.com/en-us/azure/data-factory/tutorial-incremental-copy-change-data-capture-feature-portal
- Price: $0.25 per DIU-hour (Azure IR data movement), $1 per 1,000 orchestration runs, $0.005 per hour pipeline
  activity. Rounding of Copy duration: UNVERIFIED.
- ADF's Parquet type mapping for `binary(10)` LSNs and `datetime2`: UNVERIFIED; checked live against the bronze
  schema the Spark job reads.

## 5. Auto-destroy and budget

- `azurerm_logic_app_action_http` has no authentication argument; `azurerm_logic_app_action_custom` takes raw JSON
  with `"authentication": {"type": "ManagedServiceIdentity", "audience": "https://management.azure.com/"}`.
  `azurerm_logic_app_workflow` has an `identity` block; trigger `azurerm_logic_app_trigger_recurrence`.
  https://learn.microsoft.com/en-us/azure/logic-apps/logic-apps-securing-a-logic-app
- Consumption cost: first 4,000 built-in actions free, then $0.000025 each.
- Permission needed to delete a resource group whose resources the identity has no explicit rights on: UNVERIFIED
  (custom role with `resourceGroups/read` and `resourceGroups/delete` is tried first, Contributor is the fallback).
- `azurerm_consumption_budget_subscription`: `amount`, `time_grain`, `time_period.start_date` (first of a month),
  `notification { operator, threshold, threshold_type, contact_emails }`. Cost data arrives within 8-24 hours and
  budgets are evaluated every 24 hours, so the budget cannot stop a single session; only the TTL can.
  https://learn.microsoft.com/en-us/azure/cost-management-billing/costs/tutorial-acm-create-budgets

## 6. Snowflake reading Delta (Delta Direct)

- `CREATE CATALOG INTEGRATION ... CATALOG_SOURCE = OBJECT_STORE TABLE_FORMAT = DELTA ENABLED = TRUE`;
  `CREATE EXTERNAL VOLUME ... STORAGE_PROVIDER = 'AZURE' STORAGE_BASE_URL = 'azure://...' AZURE_TENANT_ID = '...'
  ALLOW_WRITES = FALSE` (ACCOUNTADMIN only); `CREATE ICEBERG TABLE t EXTERNAL_VOLUME = ... CATALOG = ...
  BASE_LOCATION = '<dir with _delta_log>'`; `AUTO_REFRESH` defaults to FALSE; `ALTER ICEBERG TABLE t REFRESH` (owner
  role only, not in a transaction). https://docs.snowflake.com/en/sql-reference/sql/create-iceberg-table-delta
- Supported: Delta reader protocol up to 3 (deletion vectors since 2026-03-02), added/dropped columns on refresh.
  Not supported: row tracking, change data files, protocol evolution, Parquet field IDs (risk with column mapping
  `id`). Types: BOOLEAN, DATE, DECIMAL(p<=38), LONG to NUMBER(20,0), TIMESTAMP_NTZ to TIMESTAMP_NTZ(6).
  https://docs.snowflake.com/en/user-guide/tables-iceberg-delta-direct,
  https://docs.snowflake.com/en/user-guide/tables-iceberg-data-types
- Checkpoints are not required; one refresh processes at most 1,000 commits after the last checkpoint.
- Azure access: `DESC EXTERNAL VOLUME` gives `AZURE_CONSENT_URL` and `AZURE_MULTI_TENANT_APP_NAME`; after consent,
  Storage Blob Data Reader on the storage account scope. The service principal can take an hour or more to appear;
  role changes up to 10 minutes. Use `azure://<account>.dfs.core.windows.net/...` for ADLS Gen2.
  https://docs.snowflake.com/en/user-guide/tables-iceberg-configure-external-volume-azure
- Delta Direct on trial accounts: UNVERIFIED (Iceberg is listed for all accounts). Policies on Delta-based Iceberg
  tables: UNVERIFIED; only the normal mart tables carry policies.

## 7. Local emulation

- Azurite does not support ADLS Gen2. https://learn.microsoft.com/en-us/azure/storage/common/storage-use-azurite
- SQL Server 2022 Linux container: `MSSQL_PID=Developer`, `MSSQL_AGENT_ENABLED=true` (CDC capture needs Agent
  locally). Latest tag `mcr.microsoft.com/mssql/server:2022-CU27-GDR1-ubuntu-22.04`.
  https://learn.microsoft.com/en-us/sql/linux/sql-server-linux-configure-environment-variables
- `azure-identity` 1.27.0, `pyodbc` 5.4.0 (PyPI).
