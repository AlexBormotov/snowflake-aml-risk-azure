{{ automate_dv.sat(src_pk='TRANSACTION_HK', src_hashdiff={'source_column': 'TRANSACTION_HASHDIFF', 'alias': 'HASHDIFF'},
                   src_payload=['AMOUNT_MINOR', 'CURRENCY', 'BOOKING_DATE', 'VALUE_DATE', 'CHANNEL', 'DEVICE_ID',
                                '_IS_DELETED'],
                   src_eff='EFFECTIVE_FROM', src_ldts='LOAD_DATETIME', src_source='RECORD_SOURCE',
                   source_model='stg_transactions') }}
