{{ config(enabled=(target.type == 'snowflake')) }}

-- After a full rebuild the governance post-hook (plan.md D2) must leave the mart under the segment row access
-- policy and every pii column tagged. Snowflake only; runs in the live window (A4).
{%- set mart = ref('mart_customer_account_daily') %}

select 'row access policy missing' as problem
where not exists (
    select 1
    from table(information_schema.policy_references(ref_entity_name => '{{ mart }}', ref_entity_domain => 'table'))
    where policy_kind = 'ROW_ACCESS_POLICY' and policy_name = 'SEGMENT_ACCESS'
)

union all

select 'PII tag missing on full_name' as problem
where not exists (
    select 1
    from table(information_schema.tag_references('{{ mart }}.FULL_NAME', 'column'))
    where tag_name = 'PII'
)
