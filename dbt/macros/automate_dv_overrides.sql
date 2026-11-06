{#- automate_dv quotes every column name it generates. Model metadata is written in upper case, which Snowflake
    resolves like unquoted names; Postgres folds unquoted names to lower case, so quoting "CUSTOMER_ID" there would
    create a second, case-sensitive name. Quoting the lower-case form keeps both adapters on plain unquoted names. -#}
{%- macro postgres__escape_column_name(column) -%}
    {%- if column | first == "'" and column | last == "'" -%}
        {%- do return(column) -%}
    {%- endif -%}
    {%- do return('"' ~ (column | replace('"', '') | trim | lower) ~ '"') -%}
{%- endmacro -%}
