# CDC ingestion pipeline activities (WU-12). The net-changes query is rendered from the same file the local tests
# run (source_db/sql/net_changes.sql), with ADF expressions in place of the window values from etl.open_window.
locals {
  open_window = "activity('OpenWindow').output.firstRow"

  net_changes_query = trimspace(templatefile("${path.module}/../../source_db/sql/net_changes.sql", {
    capture_instance = "@{${local.open_window}.capture_instance}"
    from_lsn         = "@{${local.open_window}.from_lsn}"
    to_lsn           = "@{${local.open_window}.to_lsn}"
  }))

  cdc_ingest_activities = templatefile("${path.module}/adf/cdc_ingest.activities.json.tftpl", {
    net_changes_query     = local.net_changes_query
    source_dataset        = "core_banking_sql"
    source_linked_service = "core_banking_sql"
    bronze_dataset        = "bronze_parquet"
  })
}
