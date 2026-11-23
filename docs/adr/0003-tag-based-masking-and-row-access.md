---
status: proposed
---

# PII masking by tag and segment access by row policy, attached by dbt

**Context.** Marts carry customer PII and serve three reader roles with different rights: investigators see clear
PII, analysts and BI readers see it masked, and each role sees only its customer segments. dbt rebuilds marts with
`CREATE OR REPLACE`, which drops policy attachments, and a future grant would expose each rebuilt table before its
policies are back.

**Decision.** Terraform owns the policies: tag `GOVERNANCE.PII` carrying one masking policy per data type, and row
access policy `SEGMENT_ACCESS` reading the role-to-segment table `GOVERNANCE.ROLE_SEGMENT_MAP`. dbt marks columns
with `meta: {pii: true}` and models with `meta: {row_access: <column>}`; a post-hook attaches the tag and policy
after every build, and reader roles get `SELECT` through dbt `grants`, applied after post-hooks, never through
future grants on `MART`. The test `governance_survives_rebuild` checks the attachments after a rebuild.

**Consequences.** A new PII column is protected by one line of model metadata, and segment rights change by editing
`var.role_segments` in Terraform without touching models. The guarantee depends on dbt-snowflake applying grants
after post-hooks (checked in the live window). Silver in schema `SILVER` holds clear PII and is readable by
`TRANSFORMER` only. Postgres, the local stand-in, has no tag-based masking, so these checks run only in Snowflake.

## Considered options

- Masking policies attached per column in Terraform: every new column needs an infra change, and rebuilds drop them.
- Secure views per role: one view per role and model, and the base tables still need protecting.
