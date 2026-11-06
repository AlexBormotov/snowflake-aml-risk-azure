{#- Postgres plans joins from table statistics, and a table built by CREATE TABLE AS has none until autovacuum
    catches up; without them the mart's joins degrade to nested loops. Snowflake keeps its own metadata. -#}
{% macro refresh_statistics() -%}
    {%- if execute and target.type == 'postgres' and model.config.materialized in ('table', 'incremental') -%}
        analyze {{ this }}
    {%- endif -%}
{%- endmacro %}
