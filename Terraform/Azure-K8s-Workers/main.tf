
terraform {
  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 4.0"
    }
  }
}

provider "azurerm" {
  features {}
  subscription_id = var.subscription_id
}

data "azurerm_virtual_network" "existing" {
  name                = var.virtual_network_name
  resource_group_name = var.resource_group_name
}

data "azurerm_subnet" "existing" {
  name                 = var.subnet_name
  virtual_network_name = data.azurerm_virtual_network.existing.name
  resource_group_name  = var.resource_group_name
}

locals {
  workers = {
    k8s-worker1 = {
      ip   = "172.16.0.5"
      size = var.worker1_size
    }
    k8s-worker2 = {
      ip   = "172.16.0.6"
      size = var.worker2_size
    }
  }
}

resource "azurerm_network_interface" "worker" {
  for_each            = local.workers
  name                = "${each.key}-nic"
  location            = var.location
  resource_group_name = var.resource_group_name

  ip_configuration {
    name                          = "internal"
    subnet_id                     = data.azurerm_subnet.existing.id
    private_ip_address_allocation = "Static"
    private_ip_address            = each.value.ip
    primary                       = true
  }

  tags = {
    environment = "lab"
    managed_by  = "terraform"
    project     = "kubernetes"
  }
}

resource "azurerm_linux_virtual_machine" "worker" {
  for_each                        = local.workers
  name                            = each.key
  computer_name                   = each.key
  location                        = var.location
  resource_group_name             = var.resource_group_name
  size                            = each.value.size
  admin_username                  = var.admin_username
  disable_password_authentication = true
  network_interface_ids = [
    azurerm_network_interface.worker[each.key].id
  ]

  admin_ssh_key {
    username   = var.admin_username
    public_key = var.ssh_public_key
  }

  os_disk {
    name                 = "${each.key}-osdisk"
    caching              = "ReadWrite"
    storage_account_type = "Standard_LRS"
    disk_size_gb         = 30
  }

  source_image_reference {
    publisher = "Canonical"
    offer     = "0001-com-ubuntu-server-jammy"
    sku       = "22_04-lts-gen2"
    version   = "latest"
  }

  tags = {
    environment = "lab"
    managed_by  = "terraform"
    project     = "kubernetes"
  }
}
