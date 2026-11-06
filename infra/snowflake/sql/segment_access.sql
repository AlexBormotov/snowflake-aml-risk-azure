exists (select 1 from ${mapping_table} m where m.role_name = current_role() and m.segment = ROW_SEGMENT)
