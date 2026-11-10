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

variable "snowflake_service_principal" {
  description = "Display name of Snowflake's service principal after consent (infra/snowflake output); empty until then."
  type        = string
  default     = ""
}
