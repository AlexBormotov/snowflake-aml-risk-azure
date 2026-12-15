# Live window checklist (plan.md A4)

Checks that need a Snowflake trial or Azure, deferred to one final window. Each unit adds its rows when it is
committed; a row is ticked only after the check has run green and its negative control has gone red.

## Pending checks

| Unit | Command | Expect | Negative control |
|---|---|---|---|
| WU-09 | `make up && make smoke`, then `make down` (after `make bootstrap`) | `make up` creates the pool (Spark quota above zero); the report prints Java 11, Spark 3.5.x, `Delta-Lake/3.2.x`, the table features, the cold start (to `docs/cost-report.md`) and `3 of 3 core tables captured`, exit 0 | none in the window; locally `tests/spark/test_smoke_job.py` |
| WU-03 | `make sf-ping` | prints `account=<org>-<account>` | none |
| WU-04 | `make sf-test` | apply succeeds, follow-up plan empty, `tests/snowflake` green | set `role_segments.AML_ANALYST = ["RETAIL", "SME"]`, apply: the row test goes red |
| WU-06 | `make load-dev TARGET=snowflake` | every table prints `ok`, exit 0 | none in the window; covered locally by `test_load_reports_mismatch_when_raw_differs_from_silver` |
| WU-07 | `make demo-local DBT_TARGET=dev` | all tests pass, including `governance_survives_rebuild` | detach the row access policy from the mart: `governance_survives_rebuild` goes red |
| WU-08 | `make reconcile TARGET=snowflake` | every audit row matches, exit 0 | add one cent to a mart row: exit 1, `first differing layer: mart` |
| WU-10 | `make az-login && make bootstrap`, then `make bootstrap-test` | apply succeeds; the tagged expired group is gone within 15 min; budget `aml-monthly` is 12 | the expired group without `managed_by` survives (in the script); locally 10 mutations each turn `terraform test` red |
| WU-11 | `make sf-test`, open `terraform -chdir=infra/snowflake output -raw azure_consent_url` once, then `make up && make down` | apply succeeds, `make down` exits 0 with `no leftovers outside the persistent set` | `az storage account create` of one stray account in a new group, then `make check-leftovers`: exit 1 naming it; locally 10 Terraform and 5 Python mutations go red |
| WU-13 | `make up && make demo && make down` with `SCALE=small`, one session | every step logs its wall time; reconcile exits 0 with source read from Azure SQL; `make down` exits 0; numbers go to `docs/cost-report.md` | add one cent to a mart row and rerun `python -m reconcile.reconcile --target snowflake --source-db --silver <abfss silver>`: exit 1, `first differing layer: mart`; locally the TTL warning fires at 9 minutes and not at 11, and the T-SQL checksum mutation goes red |
| WU-12 | ADF pipeline run twice in a session (`make demo` ingestion step) | first run lands every table, second lands nothing; re-running a landed window and merging leaves silver unchanged | none in the window; covered locally by `tests/source_db` |

Order: `make bootstrap` runs before `make sf-test`, because `infra/snowflake` keeps its state in the bootstrap
storage account (`.secrets/backend.hcl`).
The window starts with `make az-login`, `make bootstrap`, `make up`, `make smoke`, `make down` (A5): a zero Spark
quota or a free database without CDC stops the window there.

## Facts not verifiable locally

Each is assumed by committed code; a failure in the window means a fix there, recorded in `plan.md`.

- WU-04: `snowflake_execute` runs a `CREATE TABLE ... AS SELECT * FROM VALUES` under the provider's warehouse.
- WU-04: `snowflake_grant_privileges_to_account_role` accepts `object_type = "TAG"` and `"ROW ACCESS POLICY"` with
  `APPLY`.
- WU-04: a row access policy body can read a table in another schema of the same database as the policy owner.
- WU-04: `USE ROLE` to a role inherited through `SYSADMIN` works for the admin user in the test session.
- WU-06: `PUT` to the user stage and `COPY INTO ... MATCH_BY_COLUMN_NAME = CASE_INSENSITIVE` load the Parquet
  snapshot, including `BOOLEAN` and `DATE` columns, as role `LOADER`.
- WU-07: dbt-snowflake applies `grants` after post-hooks in the table materialization (A6).
- WU-07: `information_schema.policy_references` and `tag_references` resolve the mart's fully qualified name as
  rendered by dbt (`"AML"."MART"."..."` or unquoted).
- WU-10: `Microsoft.Sql/servers/databases@2025-01-01` with `useFreeLimit` creates the free serverless database in
  `swedencentral` (A8: `westeurope` refused the trial subscription with `RequestDisallowedByAzure`).
- WU-10: the custom role with `resourceGroups/read` and `/delete` is enough for the workflow to delete a group and
  its contents (D6 fallback: Contributor).
- WU-10: Consumption Logic App HTTP actions authenticate with the system-assigned identity
  (`ManagedServiceIdentity`, audience `https://management.azure.com/`); the resource group list filter by tag
  name and value works.
- WU-10: the budget accepts a start date of the first of the current month.
- WU-10: the azurerm backend with `use_azuread_auth` works against a storage account with shared keys disabled,
  given Storage Blob Data Contributor (role propagation up to 10 minutes).
- WU-09: the Synapse driver's Python sees the `--python-files` zip, and `deltalake` reads the smoke table's
  protocol and history from the `synapse` container (the workspace's default filesystem).
- WU-11: a Synapse workspace accepts `azuread_authentication_only = true` without a SQL administrator login, and a
  default ADLS Gen2 filesystem on an account with shared keys disabled.
- WU-11: the workspace creator is Synapse Administrator, so the operator can submit Spark jobs without a Synapse
  role assignment in Terraform.
- WU-11: `create user [<factory name>] from external provider` finds the factory's managed identity by name.
- WU-11: the external volume's `AZURE_CONSENT_URL` carries the app's `client_id` parameter, and Snowflake's service
  principal is found in Entra by it; the `blob.core.windows.net` volume URL works for the HNS lake account.
- WU-11: `az group update --set tags.expires_at=...` changes one tag and keeps the others.
- WU-12: CDC can be enabled on the free-offer database and its built-in capture scheduler captures within
  `apply_and_capture`'s 180 s timeout (locally SQL Agent captures).
- WU-12: ADF's Copy to Parquet keeps the bronze schema the Spark job reads: `binary(10)` LSN, `int` operation,
  `bigint`, `nvarchar` and `date` as Parquet INT64, string and DATE. The local stand-in writes exactly the
  generator's schema (asserted); ADF's own type mapping is unverified.
- WU-12: a Lookup on a stored procedure (`etl.open_window`) returns its result set as `firstRow`; `@{...}`
  interpolation works in a Copy `sqlReaderQuery` expression.
- WU-13: `create iceberg table ... catalog = 'AML_DELTA' base_location = 'core_banking/<table>/'` reads the Delta
  table Synapse wrote, and `DESCRIBE TABLE` on it lists the Delta column names, which the `SILVER.<T>` views quote.
- WU-13: `az synapse spark job submit --python-files` puts the zip on the job's Python path, and the Synapse workspace
  identity reads and writes the lake through its Storage Blob Data Contributor role.
- WU-13: `az rest` replaces `{subscriptionId}` and the ARM `createRun` and `pipelineruns` calls start and report the
  ADF run.
- WU-13: `deltalake` reads `abfss://` with `use_azure_cli`, through the same `az login` as the other steps.
