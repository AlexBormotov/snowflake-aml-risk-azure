variable "snowflake_account" {
  description = "Account identifier in the form orgname-accountname."
  type        = string
}

variable "snowflake_user" {
  description = "Admin user that runs Terraform with key-pair auth."
  type        = string
}

variable "private_key_path" {
  description = "Path to the admin user's encrypted PKCS#8 private key."
  type        = string
}

variable "private_key_passphrase" {
  description = "Passphrase of the private key."
  type        = string
  sensitive   = true
}

variable "database_name" {
  type    = string
  default = "AML"
}

variable "warehouse_name" {
  type    = string
  default = "AML_WH"
}

variable "monthly_credit_quota" {
  description = "Credits per month before the warehouse is suspended."
  type        = number
  default     = 10
}

variable "secrets_dir" {
  description = "Directory holding <user>.pub public keys for the service users (git-ignored)."
  type        = string
  default     = "../../.secrets"
}

variable "pii_clear_roles" {
  description = "Roles that read PII in clear. TRANSFORMER builds marts from tagged vault columns, so it must see clear values."
  type        = list(string)
  default     = ["AML_INVESTIGATOR", "TRANSFORMER"]
}

variable "role_segments" {
  description = "Customer segments each role may see through the row access policy."
  type        = map(list(string))
  default = {
    AML_INVESTIGATOR = ["RETAIL", "SME"]
    AML_ANALYST      = ["RETAIL"]
    BI_READER        = ["RETAIL", "SME"]
    TRANSFORMER      = ["RETAIL", "SME"]
  }
}

variable "azure_tenant_id" {
  description = "Entra tenant of the Azure subscription (infra/bootstrap output tenant_id)."
  type        = string
}

variable "lake_storage_account" {
  description = "Name of the session lake account, fixed by infra/bootstrap (output lake_storage_account_name)."
  type        = string
}
