{{ automate_dv.sat(src_pk='ACCOUNT_HK', src_hashdiff={'source_column': 'ACCOUNT_HASHDIFF', 'alias': 'HASHDIFF'},
                   src_payload=['IBAN', 'CURRENCY', 'OPENED_DATE', '_IS_DELETED'],
                   src_eff='EFFECTIVE_FROM', src_ldts='LOAD_DATETIME', src_source='RECORD_SOURCE',
                   source_model='stg_accounts') }}
