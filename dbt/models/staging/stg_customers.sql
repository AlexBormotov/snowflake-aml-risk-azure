{%- set yaml_metadata -%}
source_model:
  core_banking: customers
derived_columns:
  RECORD_SOURCE: "!core_banking.customers"
  LOAD_DATETIME: "{{ load_ts() }}"
  EFFECTIVE_FROM: "{{ load_ts() }}"
hashed_columns:
  CUSTOMER_HK: CUSTOMER_ID
  CUSTOMER_HASHDIFF:
    is_hashdiff: true
    columns:
      - FULL_NAME
      - EMAIL
      - PHONE
      - DATE_OF_BIRTH
      - ADDRESS
      - SEGMENT
      - _IS_DELETED
{%- endset -%}

{%- set metadata = fromyaml(yaml_metadata) -%}

{{ automate_dv.stage(include_source_columns=true,
                     source_model=metadata['source_model'],
                     derived_columns=metadata['derived_columns'],
                     hashed_columns=metadata['hashed_columns'],
                     ranked_columns=none) }}
