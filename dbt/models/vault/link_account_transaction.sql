{{ automate_dv.link(src_pk='ACCOUNT_TRANSACTION_HK', src_fk=['TRANSACTION_HK', 'DEBIT_ACCOUNT_HK', 'CREDIT_ACCOUNT_HK'],
                    src_ldts='LOAD_DATETIME', src_source='RECORD_SOURCE', source_model='stg_transactions') }}
