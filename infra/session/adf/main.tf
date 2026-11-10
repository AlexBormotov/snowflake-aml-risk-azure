# CDC ingestion pipeline activities (WU-12), a module of its own so tests can render them with `terraform console`
# without the session's backend. The net-changes query is rendered from the same file the local tests run
# (source_db/sql/net_changes.sql), with ADF expressions in place of the window values from etl.open_window.

variable "source_dataset" {
  type = string
}

variable "source_linked_service" {
  type = string
}

variable "bronze_dataset" {
  type = string
}

locals {
  open_window = "activity('OpenWindow').output.firstRow"

  net_changes_query = trimspace(templatefile("${path.module}/../../../source_db/sql/net_changes.sql", {
    capture_instance = "@{${local.open_window}.capture_instance}"
    from_lsn         = "@{${local.open_window}.from_lsn}"
    to_lsn           = "@{${local.open_window}.to_lsn}"
  }))

  cdc_ingest_activities = templatefile("${path.module}/cdc_ingest.activities.json.tftpl", {
    net_changes_query     = local.net_changes_query
    source_dataset        = var.source_dataset
    source_linked_service = var.source_linked_service
    bronze_dataset        = var.bronze_dataset
  })
}

output "cdc_ingest_activities" {
  value = local.cdc_ingest_activities
}
