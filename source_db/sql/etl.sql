-- CDC watermark per source table. ADF and the local stand-in run the same sequence per row of etl.cdc_tables:
-- etl.open_window, the net-changes query (net_changes.sql) when change_count > 0, then etl.commit_window.
-- The watermark moves only in commit_window, after the window has landed, so a failed run repeats its window.
--
-- Schema drift: CDC does not capture a column added after its capture instance was created. After such a change,
-- etl.rotate_capture_instance creates a second instance that includes the column and marks it pending.
-- open_window keeps reading the old instance up to the LSN just below the new instance's start, then switches the
-- table to the new instance, so no change is read twice or skipped and the pipeline itself does not change.
create schema etl;
GO
create table etl.cdc_tables (
    table_name sysname not null primary key,
    capture_instance sysname not null,
    last_lsn binary(10) null,
    last_window_id int not null default 0,
    pending_capture_instance sysname null,
    retired_capture_instance sysname null
);
GO
create procedure etl.count_changes
    @capture_instance sysname, @from_lsn binary(10), @to_lsn binary(10), @change_count int output
as
begin
    set nocount on;
    set @change_count = 0;
    if @from_lsn > @to_lsn
        return;
    declare @count_sql nvarchar(max) = concat(
        N'select @n = count(*) from cdc.', quotename(@capture_instance + N'_CT'),
        N' where __$start_lsn between @from_lsn and @to_lsn');
    exec sys.sp_executesql @count_sql, N'@n int output, @from_lsn binary(10), @to_lsn binary(10)',
        @n = @change_count output, @from_lsn = @from_lsn, @to_lsn = @to_lsn;
end;
GO
create procedure etl.open_window @table_name sysname
as
begin
    set nocount on;
    declare @capture_instance sysname, @pending sysname, @last_lsn binary(10), @last_window_id int;
    select
        @capture_instance = capture_instance, @pending = pending_capture_instance,
        @last_lsn = last_lsn, @last_window_id = last_window_id
    from etl.cdc_tables
    where table_name = @table_name;
    if @capture_instance is null
        throw 50001, 'table is not listed in etl.cdc_tables', 1;

    -- The pending instance's start is known once capture has processed its creation. Until then nothing is read:
    -- a change read from the old instance past that start would reach silver without the new column, and the
    -- Spark MERGE ignores a second delivery with the same LSN.
    declare @boundary binary(10) = null, @unread int, @waiting bit = 0;
    if @pending is not null and sys.fn_cdc_get_min_lsn(@pending) = 0x00000000000000000000
        set @waiting = 1;
    if @pending is not null and @waiting = 0
    begin
        set @boundary = sys.fn_cdc_decrement_lsn(sys.fn_cdc_get_min_lsn(@pending));
        declare @old_from binary(10) = coalesce(sys.fn_cdc_increment_lsn(@last_lsn),
                                               sys.fn_cdc_get_min_lsn(@capture_instance));
        exec etl.count_changes @capture_instance, @old_from, @boundary, @unread output;
        if @unread = 0
        begin
            update etl.cdc_tables
            set retired_capture_instance = capture_instance, capture_instance = @pending,
                pending_capture_instance = null,
                last_lsn = case when last_lsn is null or last_lsn < @boundary then @boundary else last_lsn end
            where table_name = @table_name;
            select @capture_instance = @pending, @pending = null, @boundary = null;
            select @last_lsn = last_lsn from etl.cdc_tables where table_name = @table_name;
        end;
    end;

    declare @min_lsn binary(10) = sys.fn_cdc_get_min_lsn(@capture_instance);
    if @min_lsn = 0x00000000000000000000
        throw 50002, 'capture instance does not exist', 1;
    if @last_lsn < sys.fn_cdc_decrement_lsn(@min_lsn)
    begin
        -- CDC cleanup removed changes the watermark has not read: landing the window would silently skip them.
        declare @message nvarchar(2048) = concat(
            'watermark ', convert(varchar(22), @last_lsn, 1), ' of ', @table_name,
            ' is below the minimum LSN ', convert(varchar(22), @min_lsn, 1), ' of ', @capture_instance);
        throw 50003, @message, 1;
    end;

    declare @from_lsn binary(10) = coalesce(sys.fn_cdc_increment_lsn(@last_lsn), @min_lsn);
    if @from_lsn < @min_lsn
        set @from_lsn = @min_lsn;
    declare @to_lsn binary(10) = sys.fn_cdc_get_max_lsn();
    if @boundary is not null and @boundary < @to_lsn
        set @to_lsn = @boundary;  -- the old instance is read only up to where the pending one starts
    declare @change_count int = 0;
    if @waiting = 0
        exec etl.count_changes @capture_instance, @from_lsn, @to_lsn, @change_count output;

    select
        @table_name as table_name,
        @capture_instance as capture_instance,
        convert(varchar(22), @from_lsn, 1) as from_lsn,
        convert(varchar(22), @to_lsn, 1) as to_lsn,
        @last_window_id + 1 as window_id,
        @change_count as change_count;
end;
GO
create procedure etl.commit_window @table_name sysname, @window_id int, @to_lsn varchar(22)
as
begin
    set nocount on;
    update etl.cdc_tables
    set last_lsn = convert(binary(10), @to_lsn, 1), last_window_id = @window_id
    where table_name = @table_name and last_window_id = @window_id - 1;
    if @@rowcount = 0
        throw 50004, 'window is already committed or out of order', 1;
end;
GO
-- Run by the database owner after adding a column to a captured table. Not called by the pipeline, whose
-- identity needs no rights to change CDC.
create procedure etl.rotate_capture_instance @table_name sysname
as
begin
    set nocount on;
    declare @pending sysname, @retired sysname;
    select @pending = pending_capture_instance, @retired = retired_capture_instance
    from etl.cdc_tables
    where table_name = @table_name;
    if @@rowcount = 0
        throw 50001, 'table is not listed in etl.cdc_tables', 1;
    if @pending is not null
        throw 50005, 'a capture instance rotation is already pending for this table', 1;
    if @retired is not null  -- SQL Server allows two capture instances per table
    begin
        exec sys.sp_cdc_disable_table @source_schema = N'dbo', @source_name = @table_name,
            @capture_instance = @retired;
        update etl.cdc_tables set retired_capture_instance = null where table_name = @table_name;
    end;
    declare @new sysname = concat(N'dbo_', @table_name, N'_', format(sysutcdatetime(), 'yyyyMMddHHmmssfff'));
    exec sys.sp_cdc_enable_table @source_schema = N'dbo', @source_name = @table_name, @role_name = null,
        @supports_net_changes = 1, @capture_instance = @new;
    update etl.cdc_tables set pending_capture_instance = @new where table_name = @table_name;
end;
