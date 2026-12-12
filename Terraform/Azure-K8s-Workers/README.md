# Azure Kubernetes Workers - Terraform

This project provisions two Azure Linux virtual machines as Kubernetes worker nodes using Terraform.

## Infrastructure

| Component | Configuration |
|---|---|
| Cloud | Microsoft Azure |
| Resource Group | k8s-master_group |
| Region | East US |
| Virtual Network | vnet-eastus-1 |
| Subnet | snet-eastus-1 |
| Worker 1 | 172.16.0.5 |
| Worker 2 | 172.16.0.6 |
| VM Size | Standard_D2nls_v6 |
| Operating System | Ubuntu 22.04 LTS |

## Terraform Files

- main.tf: Azure provider, network lookups, NICs and worker VMs.
- variables.tf: Input variables.
- versions.tf: Terraform version requirement.
- outputs.tf: Worker IP addresses and VM IDs.
- terraform.tfvars.example: Example configuration.

## Commands

```bash
terraform init
terraform fmt
terraform validate
terraform plan