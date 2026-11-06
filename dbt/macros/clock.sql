{#- Load timestamp of the current run, from var `load_ts` (ISO date or timestamp) or the wall clock. -#}
{% macro load_ts() -%}
    {%- if var('load_ts') -%}
        cast('{{ var("load_ts") }}' as timestamp)
    {%- else -%}
        cast(current_timestamp as timestamp)
    {%- endif -%}
{%- endmacro %}
