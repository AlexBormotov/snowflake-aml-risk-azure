select * from cdc.fn_cdc_get_net_changes_${capture_instance}(${from_lsn}, ${to_lsn}, N'all')
