variable "expires_at" {
  description = "UTC time after which the auto-destroy workflow deletes the session group, e.g. 2026-11-07T10:30:00Z. Set by `make up`; `make extend` moves it without Terraform."
  type        = string

  validation {
    condition     = can(regex("^\\d{4}-\\d{2}-\\d{2}T\\d{2}:\\d{2}:\\d{2}Z$", var.expires_at))
    error_message = "expires_at must be UTC in the form YYYY-MM-DDTHH:MM:SSZ."
  }
}

variable "client_ip" {
  description = "Public IP of the machine running the session, allowed through the SQL and Synapse firewalls."
  type        = string
}

variable "snowflake_client_id" {
  description = "Client ID of Snowflake's app after consent (infra/snowflake output azure_client_id); empty until then."
  type        = string
  default     = ""

  validation {
    # A client ID, never a display name: names are not unique, so a look-alike app could get the lake role.
    condition     = var.snowflake_client_id == "" || can(regex("^[0-9a-fA-F]{8}-([0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}$", var.snowflake_client_id))
    error_message = "snowflake_client_id must be empty or a GUID."
  }
}
