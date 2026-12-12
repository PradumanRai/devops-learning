variable "subscription_id" {
  type        = string
  description = "Azure subscription ID."
}

variable "resource_group_name" {
  type    = string
  default = "k8s-master_group"
}

variable "location" {
  type    = string
  default = "East US"
}

variable "virtual_network_name" {
  type    = string
  default = "vnet-eastus-1"
}

variable "subnet_name" {
  type    = string
  default = "snet-eastus-1"
}

variable "admin_username" {
  type    = string
  default = "azureuser"
}

variable "ssh_public_key" {
  type        = string
  sensitive   = true
  description = "SSH public key content."
}

variable "worker1_size" {
  type    = string
  default = "Standard_D2nls_v6"
}

variable "worker2_size" {
  type    = string
  default = "Standard_D2nls_v6"
}