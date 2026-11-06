{{ automate_dv.sat(src_pk='CUSTOMER_HK', src_hashdiff={'source_column': 'CUSTOMER_HASHDIFF', 'alias': 'HASHDIFF'},
                   src_payload=['FULL_NAME', 'EMAIL', 'PHONE', 'DATE_OF_BIRTH', 'ADDRESS', 'SEGMENT', '_IS_DELETED'],
                   src_eff='EFFECTIVE_FROM', src_ldts='LOAD_DATETIME', src_source='RECORD_SOURCE',
                   source_model='stg_customers') }}
