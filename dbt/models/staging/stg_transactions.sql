{%- set yaml_metadata -%}
source_model:
  core_banking: transactions
derived_columns:
  RECORD_SOURCE: "!core_banking.transactions"
  LOAD_DATETIME: "{{ load_ts() }}"
  EFFECTIVE_FROM: "{{ load_ts() }}"
hashed_columns:
  TRANSACTION_HK: TRANSACTION_ID
  DEBIT_ACCOUNT_HK: DEBIT_ACCOUNT_ID
  CREDIT_ACCOUNT_HK: CREDIT_ACCOUNT_ID
  ACCOUNT_TRANSACTION_HK:
    - TRANSACTION_ID
    - DEBIT_ACCOUNT_ID
    - CREDIT_ACCOUNT_ID
  TRANSACTION_HASHDIFF:
    is_hashdiff: true
    columns:
      - AMOUNT_MINOR
      - CURRENCY
      - BOOKING_DATE
      - VALUE_DATE
      - CHANNEL
      - DEVICE_ID
      - _IS_DELETED
{%- endset -%}

{%- set metadata = fromyaml(yaml_metadata) -%}

{{ automate_dv.stage(include_source_columns=true,
                     source_model=metadata['source_model'],
                     derived_columns=metadata['derived_columns'],
                     hashed_columns=metadata['hashed_columns'],
                     ranked_columns=none) }}
