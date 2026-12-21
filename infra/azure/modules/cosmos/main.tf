terraform {
  required_providers {
    azurerm = {
      source = "hashicorp/azurerm"
    }
  }
}

variable "resource_group_name" {
  type = string
}

variable "location" {
  type = string
}

variable "account_name" {
  type = string
}

variable "database_name" {
  type = string
}

variable "create_app_containers" {
  description = "Create the users, resumes and usage containers."
  type        = bool
}

variable "create_phase2_containers" {
  description = "Create the watchlists, targets, postings, matches and processedEvents containers."
  type        = bool
  default     = false
}

# The live account is *serverless* (billed per request unit consumed, no provisioned
# throughput), not free tier. Free tier can only be chosen when an account is created, so
# moving to it would mean a new account and a data migration. See ADR 0004.
resource "azurerm_cosmosdb_account" "main" {
  name                = var.account_name
  resource_group_name = var.resource_group_name
  location            = var.location
  offer_type          = "Standard"
  kind                = "GlobalDocumentDB"

  free_tier_enabled             = false
  automatic_failover_enabled    = true
  public_network_access_enabled = true
  local_authentication_enabled  = true
  minimal_tls_version           = "Tls12"

  capabilities {
    name = "EnableServerless"
  }

  consistency_policy {
    consistency_level       = "Session"
    max_interval_in_seconds = 5
    max_staleness_prefix    = 100
  }

  geo_location {
    location          = var.location
    failover_priority = 0
    zone_redundant    = false
  }

  backup {
    type                = "Periodic"
    interval_in_minutes = 240
    retention_in_hours  = 8
    storage_redundancy  = "Geo"
  }

  # Matches the live account. The total throughput limit only applies to provisioned
  # throughput; Microsoft documents it as unavailable on serverless accounts, so this value
  # does not cap serverless spend. The cost guard is the budget alert in budget.tf (ADR 0004).
  capacity {
    total_throughput_limit = 4000
  }

  tags = {
    defaultExperience         = "Core (SQL)"
    "hidden-cosmos-mmspecial" = ""
    "hidden-workload-type"    = "Learning"
  }

  lifecycle {
    prevent_destroy = true
    # The IP firewall is managed in the portal: it lists personal addresses that should not
    # live in a public repository.
    ignore_changes = [ip_range_filter]
  }
}

resource "azurerm_cosmosdb_sql_database" "main" {
  name                = var.database_name
  resource_group_name = var.resource_group_name
  account_name        = azurerm_cosmosdb_account.main.name

  lifecycle {
    prevent_destroy = true
  }
}

# Existing container. Results are written by `type`; account deletion finds a user's
# results with a cross-partition query (rare, small).
resource "azurerm_cosmosdb_sql_container" "results" {
  name                  = "results"
  resource_group_name   = var.resource_group_name
  account_name          = azurerm_cosmosdb_account.main.name
  database_name         = azurerm_cosmosdb_sql_database.main.name
  partition_key_paths   = ["/type"]
  partition_key_version = 2

  indexing_policy {
    indexing_mode = "consistent"

    included_path {
      path = "/*"
    }
  }

  lifecycle {
    prevent_destroy = true
  }
}

locals {
  app_containers = {
    users   = { partition_key = "/id", default_ttl = null }
    resumes = { partition_key = "/userId", default_ttl = null }
    # TTL switched on (-1) without a default: each usage document sets its own `ttl`.
    usage = { partition_key = "/userId", default_ttl = -1 }
  }
  phase2_containers = {
    watchlists      = { partition_key = "/userId", default_ttl = null }
    targets         = { partition_key = "/targetKey", default_ttl = null }
    postings        = { partition_key = "/targetKey", default_ttl = null }
    matches         = { partition_key = "/userId", default_ttl = null }
    # TTL switched on (-1); each processed-event document sets its own 30-day ttl.
    processedEvents = { partition_key = "/eventId", default_ttl = -1 }
  }
  containers = merge(
    var.create_app_containers ? local.app_containers : {},
    var.create_phase2_containers ? local.phase2_containers : {},
  )
}

resource "azurerm_cosmosdb_sql_container" "app" {
  for_each = local.containers

  name                  = each.key
  resource_group_name   = var.resource_group_name
  account_name          = azurerm_cosmosdb_account.main.name
  database_name         = azurerm_cosmosdb_sql_database.main.name
  partition_key_paths   = [each.value.partition_key]
  partition_key_version = 2
  default_ttl           = each.value.default_ttl

  indexing_policy {
    indexing_mode = "consistent"

    included_path {
      path = "/*"
    }

    # Resume and posting text are only ever read by id; indexing them would cost
    # RUs on every write.
    dynamic "excluded_path" {
      for_each = each.key == "resumes" ? ["/text/?"] : each.key == "postings" ? ["/descriptionText/?"] : []
      content {
        path = excluded_path.value
      }
    }
  }

  lifecycle {
    prevent_destroy = true
  }
}

output "endpoint" {
  value = azurerm_cosmosdb_account.main.endpoint
}

output "primary_key" {
  value     = azurerm_cosmosdb_account.main.primary_key
  sensitive = true
}

output "database_name" {
  value = azurerm_cosmosdb_sql_database.main.name
}

output "container_names" {
  value = {
    results = azurerm_cosmosdb_sql_container.results.name
    users           = "users"
    resumes         = "resumes"
    usage           = "usage"
    watchlists      = "watchlists"
    targets         = "targets"
    postings        = "postings"
    matches         = "matches"
    processedEvents = "processedEvents"
  }
}

output "partition_keys" {
  value = merge(
    { results = "/type" },
    { for name, container in merge(local.app_containers, local.phase2_containers) : name => container.partition_key },
  )
}
