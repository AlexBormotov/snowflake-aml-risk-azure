{%- set yaml_metadata -%}
source_model:
  core_banking: accounts
derived_columns:
  RECORD_SOURCE: "!core_banking.accounts"
  LOAD_DATETIME: "{{ load_ts() }}"
  EFFECTIVE_FROM: "{{ load_ts() }}"
hashed_columns:
  ACCOUNT_HK: ACCOUNT_ID
  CUSTOMER_HK: CUSTOMER_ID
  CUSTOMER_ACCOUNT_HK:
    - CUSTOMER_ID
    - ACCOUNT_ID
  ACCOUNT_HASHDIFF:
    is_hashdiff: true
    columns:
      - IBAN
      - CURRENCY
      - OPENED_DATE
      - _IS_DELETED
{%- endset -%}

{%- set metadata = fromyaml(yaml_metadata) -%}

{{ automate_dv.stage(include_source_columns=true,
                     source_model=metadata['source_model'],
                     derived_columns=metadata['derived_columns'],
                     hashed_columns=metadata['hashed_columns'],
                     ranked_columns=none) }}
