# Research: local slice versions and capabilities (2026-11-05)

All sources read on 2026-11-05. UNVERIFIED means no official source confirmed it.

## 1. Synapse Spark runtime 3.5

- MS Learn page (ms.date 2026-09-02): Spark 3.5, Azure Linux (Mariner) 3.0, Java 17, Scala 2.12.18, Delta Lake 3.2, Python 3.11, R 4.4.1. Support ends 2028-10-31. The page description says "Python 3.10", which contradicts its own table. https://learn.microsoft.com/en-us/azure/synapse-analytics/spark/apache-spark-35-runtime
- Release notes `Spark3.5-Rel-2026-09-15.1-rc.1`: Apache Spark 3.5.5, Java 11.0.32.1, Scala 2.12.18, Python 3.11.11, Delta Lake 3.2.1.20260423.5 (Microsoft build; `delta-spark_2.12`), bundled `pyspark` module 3.5.1.5.4.20240407. https://github.com/microsoft/synapse-spark-runtime/tree/main/Synapse/spark3.5 (`Components.json`, release `.md`)
- **Java conflict:** Learn says 17, release notes say 11. Treat the release notes as authoritative for the build and confirm in a live session (`java -version` via `%%sh` or `System.getProperty`). UNVERIFIED.
- Deletion vectors: OSS Delta 3.2.1 table property `delta.enableDeletionVectors` defaults to `false` (`DeltaConfig.scala`, tag v3.2.1). https://github.com/delta-io/delta/blob/v3.2.1/spark/src/main/scala/org/apache/spark/sql/delta/DeltaConfig.scala
- Whether Synapse overrides that default (for example via `spark.databricks.delta.properties.defaults.enableDeletionVectors`): UNVERIFIED. No Synapse doc found. Check with `SHOW TBLPROPERTIES`.
- Default protocol for new tables in OSS Delta 3.2.1: minReaderVersion 1, minWriterVersion 2 (`DeltaSQLConf.scala`, `properties.defaults.min*Version`). Deletion vectors need reader 3 / writer 7. https://github.com/delta-io/delta/blob/v3.2.1/spark/src/main/scala/org/apache/spark/sql/delta/sources/DeltaSQLConf.scala, https://docs.delta.io/versioning/
- When DVs are enabled, DELETE uses them since 2.4.0, UPDATE and MERGE since 3.1.0. https://docs.delta.io/delta-deletion-vectors/

## 2. Matching local stack

- `pyspark` 3.5.5 (2025-02-27). Requires Python >=3.8. Classifiers go up to 3.11. The latest 3.5.x is 3.5.9. https://pypi.org/project/pyspark/3.5.5/
- `delta-spark` 3.2.1 (2024-09-26) requires `pyspark>=3.5.3,<3.6.0`. https://pypi.org/project/delta-spark/3.2.1/
- Spark 3.5.5 supports Java 8/11/17, Scala 2.12/2.13 and Python 3.8+. Java 11 needs `-Dio.netty.tryReflectionSetAccessible=true`. https://github.com/apache/spark/blob/v3.5.5/docs/index.md

## 3. dbt

- `dbt-core` 1.12.6 (2026-10-14), Python >=3.10, classifiers 3.10-3.14. https://pypi.org/project/dbt-core/
- `dbt-snowflake` 1.12.5 (2026-11-04), Python >=3.10, classifiers 3.10-3.13. Requires `snowflake-connector-python>=4.2.0,<6.0.0`. https://pypi.org/project/dbt-snowflake/
- `snowflake-connector-python` 5.2.0 (2026-11-04) requires Python >=3.11. https://pypi.org/project/snowflake-connector-python/
- dbt versions page (updated 2026-10-23): v2.0 released 2026-09-14 is "the current generation". v1.12 (2026-07-16) has active support until 2027-07-15. v1.11 is in critical support until 2026-12-18. v2 also ships as "dbt OSS" for Apache 2.0 needs. https://docs.getdbt.com/docs/dbt-versions/core
- The supported-platforms page (updated 2026-10-09) lists Snowflake as "Generally available" for dbt v2. Platform GA may precede local GA. https://docs.getdbt.com/docs/supported-data-platforms
- Whether v2 GA covers local CLI use on Snowflake: UNVERIFIED.

## 4. Data Vault packages

- automate_dv 0.11.5 (GitHub release 2026-02-05; Hub latest 0.11.5). `require-dbt-version: [">=1.0.0", "<3.0.0"]`. Docs say 0.11.4+ supports dbt >=1.9 and is "dbt Fusion compatible". `macros/tables/` contains `pit.sql`, `bridge.sql` and a `snowflake/` folder. The last push was 2026-02-05: about 9 months without a release. https://github.com/Datavault-UK/automate-dv, https://hub.getdbt.com/Datavault-UK/automate_dv/latest/, https://automate-dv.readthedocs.io/en/latest/versions/
- datavault4dbt 2.3.0 (2026-11-03; Hub latest 2.3.0; last push 2026-11-05). `require-dbt-version: [">=1.0.0", "<3.0.0"]`. Has `snowflake/` and `pit`. No `bridge` macro exists in `macros/tables/`. Fusion notes: https://www.datavault4dbt.com/documentation/general-usage-notes/fusion-compatibility/. https://github.com/ScalefreeCOM/datavault4dbt

## 5. Snowflake Terraform provider

Latest is `snowflakedb/snowflake` 2.22.1 (2026-10-29). https://registry.terraform.io/providers/snowflakedb/snowflake/latest, docs read from tag `v2.22.1/docs` in https://github.com/snowflakedb/terraform-provider-snowflake

| Need | Resource | Status |
|---|---|---|
| database | `snowflake_database` | Stable |
| schema | `snowflake_schema` | Stable |
| warehouse | `snowflake_warehouse` | Stable |
| resource monitor | `snowflake_resource_monitor` | Stable |
| account role | `snowflake_account_role` | Stable |
| privileges to role | `snowflake_grant_privileges_to_account_role` | Stable |
| role to role/user | `snowflake_grant_account_role` | Stable |
| tag / assignment | `snowflake_tag`, `snowflake_tag_association` | Stable |
| masking policy | `snowflake_masking_policy` | Stable |
| tag-masking association | `masking_policies` attribute on `snowflake_tag` (no separate resource) | Stable |
| row access policy | `snowflake_row_access_policy` | Stable |
| attach RAP to table | no table-level attach resource found. `snowflake_view` has a `row_access_policy` block. `snowflake_table` is **Preview**. Use SQL (`snowflake_execute`, Stable, or a dbt post-hook) | see note |
| user with RSA key | `snowflake_user` / `snowflake_service_user` with `rsa_public_key` (one line, no header) | Stable |

`snowflake_user_public_keys`, `snowflake_table` and all `snowflake_iceberg_table*` resources are Preview. To use them, add their names to `preview_features_enabled`.

## 6. Key-pair auth

- Minimum key is 2048-bit RSA, private key PEM in PKCS#8. Encrypted keys should use `-v2 aes-256-cbc`, not des3. Two slots exist, `RSA_PUBLIC_KEY` and `RSA_PUBLIC_KEY_2`. `ALTER USER ... ADD KEY PAIR` is now recommended. https://docs.snowflake.com/en/user-guide/key-pair-auth
- Terraform: `authenticator = "SNOWFLAKE_JWT"`, `private_key` (PEM with literal newlines) and `private_key_passphrase`. Env vars are `SNOWFLAKE_PRIVATE_KEY` and `SNOWFLAKE_PRIVATE_KEY_PASSPHRASE`. Both must come from one source. https://github.com/snowflakedb/terraform-provider-snowflake/blob/v2.22.1/docs/index.md
- Python connector: `authenticator="SNOWFLAKE_JWT"`, `private_key_file` and `private_key_password`. `private_key_file_pwd` is deprecated. https://docs.snowflake.com/en/developer-guide/python-connector/python-connector-connect

## 7. Delta-based Iceberg tables on trial; tool versions

- The trial page lists features unavailable on trials (for example hybrid tables and external network access). Iceberg tables and external volumes are not on that list. Explicit trial confirmation for Delta Direct on Azure is still UNVERIFIED. https://docs.snowflake.com/en/user-guide/admin-trial-account
- Delta Direct reads minReaderVersion 3 tables (Delta 4.0.0), including deletion vectors, since 2026-03-02. It does not support row tracking, CDF or protocol evolution. Each refresh processes at most 1,000 commits. Streams are not supported on partitioned tables. GA/preview status is not stated. https://docs.snowflake.com/en/release-notes/2026/other/2026-03-02-iceberg-delta-deletion-vectors, https://docs.snowflake.com/en/sql-reference/sql/create-iceberg-table-delta
- The Azure external volume container must be in the same region as the Snowflake account. https://docs.snowflake.com/en/user-guide/tables-iceberg-configure-external-volume-azure
- `ruff` 0.17.3 (2026-10-27) and `pytest` 9.2.0 (2026-10-27, Python >=3.10). https://pypi.org/project/ruff/, https://pypi.org/project/pytest/

## Implications for plan.md

- Pin Python 3.11. It matches Synapse 3.11.11 and is the top pyspark 3.5.5 classifier. Connector 5.x needs >=3.11.
- Pin `pyspark==3.5.5` (the Synapse Apache Spark version) and `delta-spark==3.2.1`. Avoid Delta 3.3+ and Spark 4 APIs.
- Use Java 11 locally to match the release notes. Re-check against Learn's "17" in the first Synapse session.
- Pin `dbt-core==1.12.6`, `dbt-snowflake==1.12.5`, `ruff==0.17.3` and `pytest==9.2.0`. dbt v2/Fusion is optional: both DV packages allow `<3.0.0`.
- Pin automate_dv 0.11.5. It has PIT and bridge. Risk: no release in about 9 months. datavault4dbt is the active fallback, but it has no bridge macro.
- Pin Terraform provider `~> 2.22`. No preview features are needed if row access policies attach via SQL and keys sit on `snowflake_user` or `snowflake_service_user`.
- Do not rely on deletion vectors being off. Set `delta.enableDeletionVectors` explicitly on Synapse tables. Avoid row tracking and CDF on tables Snowflake reads.
- Risk: whether Synapse overrides the DV default, the Java version, and Delta Direct on a trial account are all UNVERIFIED. Each needs a live check.
- Risk: running Spark locally on Windows may need Hadoop `winutils.exe`. UNVERIFIED here.
