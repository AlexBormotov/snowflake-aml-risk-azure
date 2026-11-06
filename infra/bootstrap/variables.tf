variable "location" {
  description = "Region of the persistent resources; session resources use the same one."
  type        = string
  default     = "westeurope"
}

variable "budget_contact_email" {
  description = "Address that receives the budget notifications."
  type        = string
}
