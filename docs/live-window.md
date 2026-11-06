# Live window checklist (plan.md A4)

Checks that need a Snowflake trial or Azure, deferred to one final window. Each unit adds its rows when it is
committed; a row is ticked only after the check has run green and its negative control has gone red.

## Pending checks

| Unit | Command | Expect | Negative control |
|---|---|---|---|
| WU-03 | `make sf-ping` | prints `account=<org>-<account>` | none |
| WU-04 | `make sf-test` | apply succeeds, follow-up plan empty, `tests/snowflake` green | set `role_segments.AML_ANALYST = ["RETAIL", "SME"]`, apply: the row test goes red |
| WU-06 | `make load-dev TARGET=snowflake` | every table prints `ok`, exit 0 | none in the window; covered locally by `test_load_reports_mismatch_when_raw_differs_from_silver` |
| WU-07 | `make demo-local DBT_TARGET=dev` | all tests pass, including `governance_survives_rebuild` | detach the row access policy from the mart: `governance_survives_rebuild` goes red |
| WU-08 | `make reconcile TARGET=snowflake` | every audit row matches, exit 0 | add one cent to a mart row: exit 1, `first differing layer: mart` |
| WU-12 | ADF pipeline run twice in a session (`make demo` ingestion step) | first run lands every table, second lands nothing; re-running a landed window and merging leaves silver unchanged | none in the window; covered locally by `tests/source_db` |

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
- WU-12: CDC can be enabled on the free-offer database and its built-in capture scheduler captures within
  `apply_and_capture`'s 180 s timeout (locally SQL Agent captures).
- WU-12: ADF's Copy to Parquet keeps the bronze schema the Spark job reads: `binary(10)` LSN, `int` operation,
  `bigint`, `nvarchar` and `date` as Parquet INT64, string and DATE. The local stand-in writes exactly the
  generator's schema (asserted); ADF's own type mapping is unverified.
- WU-12: a Lookup on a stored procedure (`etl.open_window`) returns its result set as `firstRow`; `@{...}`
  interpolation works in a Copy `sqlReaderQuery` expression.
