{#- Governance post-hook (plan.md D2). Terraform owns the tag GOVERNANCE.PII (with its masking policies) and the
    row access policy GOVERNANCE.SEGMENT_ACCESS; dbt attaches them after every build, because CREATE OR REPLACE
    drops attachments. Driven by metadata:
      columns:  meta: {pii: true}               -> column gets tag PII
      model:    meta: {row_access: <column>}    -> SEGMENT_ACCESS on that column
    Snowflake only: Postgres has no tag-based masking, so these checks run in the live window (A4). -#}
{% macro apply_governance() -%}
    {%- if not execute or target.type != 'snowflake' -%}
        {{ return('') }}
    {%- endif -%}
    {%- set governance = target.database ~ '.GOVERNANCE' -%}

    {%- for column in model.columns.values() if (column.get('config', {}).get('meta') or column.get('meta') or {}).get('pii') -%}
        {%- do run_query('alter table ' ~ this ~ ' modify column ' ~ column.name ~ ' set tag ' ~ governance ~ ".PII = 'true'") -%}
    {%- endfor -%}

    {%- set row_access_column = model.config.meta.get('row_access') -%}
    {%- if row_access_column -%}
        {#- Incremental models keep their policy between runs; adding it twice is an error. -#}
        {%- set attached = run_query(
            "select count(*) from table(information_schema.policy_references(ref_entity_name => '" ~ this ~
            "', ref_entity_domain => 'table')) where policy_kind = 'ROW_ACCESS_POLICY'"
        ).columns[0].values()[0] -%}
        {%- if attached == 0 -%}
            {%- do run_query('alter table ' ~ this ~ ' add row access policy ' ~ governance ~ '.SEGMENT_ACCESS on (' ~ row_access_column ~ ')') -%}
        {%- endif -%}
    {%- endif -%}
    {{ return('') }}
{%- endmacro %}

{#- SELECT for the reader roles on mart models. dbt-snowflake applies `grants` after post-hooks, so a rebuilt table
    is never readable before apply_governance has run (plan.md A6). No reader roles exist on Postgres. -#}
{% macro reader_grants() -%}
    {%- if target.type == 'snowflake' -%}
        {{ return({'select': ['AML_INVESTIGATOR', 'AML_ANALYST', 'BI_READER']}) }}
    {%- endif -%}
    {{ return({}) }}
{%- endmacro %}
