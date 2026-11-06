case when current_role() in (${clear_roles}) then VAL else date_trunc('year', VAL) end
