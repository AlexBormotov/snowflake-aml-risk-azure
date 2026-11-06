{#- Reconciliation key hash: the integer value of the first 15 hex digits of md5 over the key's text form.
    Same contract as generator/checksum.py and spark_jobs.bronze_to_silver.key_checksum; summed over keys it is an
    order-independent checksum that fits NUMBER(38,0). -#}
{% macro key_hash(column) -%}
    {{ return(adapter.dispatch('key_hash', 'aml_risk')(column)) }}
{%- endmacro %}

{% macro snowflake__key_hash(column) -%}
    to_number(substr(md5(to_varchar({{ column }})), 1, 15), 'XXXXXXXXXXXXXXX')
{%- endmacro %}

{% macro postgres__key_hash(column) -%}
    ('x' || lpad(substr(md5(cast({{ column }} as text)), 1, 15), 16, '0'))::bit(64)::bigint
{%- endmacro %}
