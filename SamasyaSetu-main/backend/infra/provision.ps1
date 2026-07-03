<#
.SYNOPSIS
    Provision Azure resources for People's Priorities backend.
.DESCRIPTION
    Creates Resource Group, Container Registry, Container Apps Environment,
    Service Bus, Storage Account, Key Vault, Redis Cache, and deploys
    the Ingestion API as a Container App.
.PARAMETER ResourceGroup
    Azure resource group name (default: rg-peoplespriorities)
.PARAMETER Location
    Azure region (default: southindia)
.PARAMETER EnvironmentName
    Container Apps Environment name (default: cae-peoplespriorities)
#>

param(
    [string]$ResourceGroup = "rg-peoplespriorities",
    [string]$Location = "centralindia",
    [string]$EnvironmentName = "cae-peoplespriorities",
    [string]$AcrName = "acrpp$(Get-Random -Maximum 999999)",
    [string]$SbNamespace = "sb-peoplespriorities",
    [string]$StorageAccount = "stpp$(Get-Random -Maximum 99999)",
    [string]$KeyVaultName = "kv-peoplespriorities",
    [string]$RedisName = "redis-pp",
    [string]$WorkerImageName = "ai-worker"
)

$ErrorActionPreference = "Stop"

Write-Host "=== Provisioning People's Priorities Azure Resources ===" -ForegroundColor Cyan
Write-Host "Resource Group: $ResourceGroup"
Write-Host "Location: $Location (Pune, 3 AZs)"
Write-Host ""

# === Step 1: Login (if not already) ===
az account show 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host "Logging into Azure..." -ForegroundColor Yellow
    az login
}

# === Step 2: Create Resource Group ===
Write-Host "[1/10] Creating Resource Group..." -ForegroundColor Green
az group create --name $ResourceGroup --location $Location

# === Step 3: Azure Container Registry ===
Write-Host "[2/10] Creating Container Registry..." -ForegroundColor Green
az acr create --name $AcrName --resource-group $ResourceGroup --sku Basic --admin-enabled
$AcrPassword = az acr credential show --name $AcrName --resource-group $ResourceGroup --query "passwords[0].value" -o tsv

# === Step 4: Container Apps Environment ===
Write-Host "[3/10] Creating Container Apps Environment..." -ForegroundColor Green
az provider register --namespace Microsoft.App 2>$null
az provider register --namespace Microsoft.OperationalInsights 2>$null
az containerapp env create --name $EnvironmentName --resource-group $ResourceGroup --location $Location

# === Step 5: Service Bus ===
Write-Host "[4/10] Creating Service Bus..." -ForegroundColor Green
az servicebus namespace create --name $SbNamespace --resource-group $ResourceGroup --location $Location --sku Basic
az servicebus queue create --namespace-name $SbNamespace --resource-group $ResourceGroup --name "feedback-raw"
az servicebus queue create --namespace-name $SbNamespace --resource-group $ResourceGroup --name "feedback-dlq"
$SbConnectionString = az servicebus namespace authorization-rule keys list `
    --namespace-name $SbNamespace --resource-group $ResourceGroup `
    --name RootManageSharedAccessKey --query "primaryConnectionString" -o tsv

# === Step 6: Storage Account + Blob Container ===
Write-Host "[5/10] Creating Storage Account..." -ForegroundColor Green
az storage account create --name $StorageAccount --resource-group $ResourceGroup --location $Location --sku Standard_LRS
$StorageKey = az storage account keys list --name $StorageAccount --resource-group $ResourceGroup --query "[0].value" -o tsv
az storage container create --name "media" --account-name $StorageAccount --account-key $StorageKey --public-access blob
$StorageConnectionString = "DefaultEndpointsProtocol=https;AccountName=$StorageAccount;AccountKey=$StorageKey;EndpointSuffix=core.windows.net"

# === Step 7: Key Vault ===
Write-Host "[6/10] Creating Key Vault..." -ForegroundColor Green
az keyvault create --name $KeyVaultName --resource-group $ResourceGroup --location $Location

# Store secrets in Key Vault
Write-Host "Storing secrets in Key Vault..." -ForegroundColor Yellow

# === Step 8: Azure Managed Redis (replaces retired Azure Cache for Redis) ===
Write-Host "[7/10] Creating Azure Managed Redis (Balanced_B0)..." -ForegroundColor Green
az config set extension.dynamic_install_allow_preview=true 2>$null
az extension add --name redisenterprise --allow-preview true 2>$null
az redisenterprise create --name $RedisName --resource-group $ResourceGroup --location $Location --sku Balanced_B0 --minimum-tls-version 1.2 --public-network-access Enabled
az redisenterprise database create --cluster-name $RedisName --resource-group $ResourceGroup --client-protocol Encrypted --clustering-policy OSSCluster --eviction-policy AllKeysLRU --access-keys-auth Enabled
$RedisKeys = az redisenterprise database list-keys --cluster-name $RedisName --resource-group $ResourceGroup | ConvertFrom-Json
$RedisPassword = $RedisKeys.primaryKey
$RedisConnectionString = "$RedisName.$Location.redis.azure.net:10000,password=$RedisPassword,ssl=True,abortConnect=False"

# === Step 9: Build and Deploy Ingestion API ===
Write-Host "[8/10] Building and pushing Ingestion API container..." -ForegroundColor Green
$GitRoot = Split-Path -Parent $PSScriptRoot
az acr build --registry $AcrName --image "api-ingestion:latest" --resource-group $ResourceGroup "$GitRoot"

Write-Host "[9/10] Deploying Ingestion API to Container Apps..." -ForegroundColor Green
az containerapp create `
    --name "api-ingestion" `
    --resource-group $ResourceGroup `
    --environment $EnvironmentName `
    --image "$AcrName.azurecr.io/api-ingestion:latest" `
    --registry-server "$AcrName.azurecr.io" `
    --registry-username $AcrName `
    --registry-password $AcrPassword `
    --target-port 8000 `
    --ingress external `
    --transport auto `
    --cpu 0.25 `
    --memory 0.5Gi `
    --min-replicas 0 `
    --max-replicas 10 `
    --secrets "storage-conn=$StorageConnectionString" `
             "sb-conn=$SbConnectionString" `
    --env-vars "AZURE_STORAGE_CONNECTION_STRING=secretref:storage-conn" `
              "SERVICEBUS_CONNECTION_STRING=secretref:sb-conn" `
              "SERVICE_BUS_QUEUE_NAME=feedback-raw" `
              "APP_ENV=production" `
              "LOG_LEVEL=INFO"

$IngestionUrl = az containerapp show --name "api-ingestion" --resource-group $ResourceGroup --query "properties.configuration.ingress.fqdn" -o tsv

# === Step 10: Build and Deploy AI Worker ===
Write-Host "[10/10] Building and pushing AI Worker container..." -ForegroundColor Green
az acr build --registry $AcrName --image "$WorkerImageName:latest" --file Dockerfile.worker "$GitRoot"

Write-Host "Deploying AI Worker to Container Apps..." -ForegroundColor Green
az containerapp create `
    --name $WorkerImageName `
    --resource-group $ResourceGroup `
    --environment $EnvironmentName `
    --image "$AcrName.azurecr.io/$WorkerImageName:latest" `
    --registry-server "$AcrName.azurecr.io" `
    --registry-username $AcrName `
    --registry-password $AcrPassword `
    --cpu 0.25 `
    --memory 0.5Gi `
    --min-replicas 1 `
    --max-replicas 10 `
    --secrets "redis-connection-string=$RedisConnectionString" `
             "sb-conn=$SbConnectionString" `
    --env-vars "SERVICEBUS_CONNECTION_STRING=secretref:sb-conn" `
              "SERVICE_BUS_QUEUE_NAME=feedback-raw" `
              "SERVICE_BUS_DLQ_NAME=feedback-dlq" `
              "AZURE_REDIS_CONNECTION_STRING=secretref:redis-connection-string" `
              "APP_ENV=production" `
              "LOG_LEVEL=INFO"

# === Step 11: Deploy Clustering Job (Container App Job) ===
Write-Host "[11/11] Deploying Clustering Job..." -ForegroundColor Green

# Rebuild image (which includes clustering_job.py)
az acr build --registry $AcrName --image "$WorkerImageName:latest" --file Dockerfile.worker "$GitRoot"

# Create the job
az containerapp job create --name "clustering-job" `
    --resource-group $ResourceGroup `
    --environment $EnvironmentName `
    --image "$AcrName.azurecr.io/$WorkerImageName" `
    --cpu 0.25 --memory 0.5Gi `
    --command "python" "run_clustering_job.py" `
    --trigger-type "Schedule" `
    --cron-expression "*/15 * * * *" `
    --replica-timeout 300 --replica-retry-limit 2 --parallelism 1 `
    --registry-server "$AcrName.azurecr.io" `
    --registry-username $AcrName `
    --registry-password $AcrPassword `
    --env-vars "APP_ENV=production" "LOG_LEVEL=INFO"

# Enable system identity
$JobPrincipalId = (az containerapp job identity assign -n "clustering-job" -g $ResourceGroup --system-assigned --query principalId -o tsv)

# Grant Key Vault access
az role assignment create --role "Key Vault Secrets User" `
    --assignee $JobPrincipalId `
    --scope "/subscriptions/$(az account show --query id -o tsv)/resourceGroups/$ResourceGroup/providers/Microsoft.KeyVault/vaults/$KeyVaultName"

Write-Host ""
Write-Host "=== Post-Provisioning: Update job with Key Vault secrets ===" -ForegroundColor Yellow
Write-Host "The job needs SUPABASE_URL and SUPABASE_SERVICE_KEY from Key Vault."
Write-Host "Use the ARM API to add secrets and env-vars (see CHANGELOG.md for details)."
Write-Host ""
Write-Host "=== Provisioning Complete ===" -ForegroundColor Cyan
Write-Host "API URL: https://$IngestionUrl"
Write-Host "Worker: $WorkerImageName"
Write-Host "Clustering Job: clustering-job (cron: */15 * * * *)"
Write-Host "Resource Group: $ResourceGroup"
Write-Host "ACR: $AcrName"
Write-Host "Redis: $RedisName.$Location.redis.azure.net:10000"
Write-Host ""
Write-Host "=== Post-Provisioning Steps ===" -ForegroundColor Yellow
Write-Host "1. Set Supabase/Gemini secrets in Key Vault:"
Write-Host "   az keyvault secret set --vault-name $KeyVaultName --name SupabaseUrl --value '<your-url>'"
Write-Host "   az keyvault secret set --vault-name $KeyVaultName --name SupabaseServiceKey --value '<your-key>'"
Write-Host "   az keyvault secret set --vault-name $KeyVaultName --name GoogleApiKey --value '<your-gemini-key>'"
Write-Host "   az keyvault secret set --vault-name $KeyVaultName --name RedisConnectionString --value '$RedisConnectionString'"
Write-Host ""
Write-Host "2. Update container apps with Key Vault secrets:"
Write-Host "   See CHANGELOG.md Phase 3 for the ARM API steps"
Write-Host ""
Write-Host "3. Update clustering job with Key Vault secrets:"
Write-Host "   See CHANGELOG.md Phase 5 for the ARM API steps"
Write-Host ""
Write-Host "4. Test: curl https://$IngestionUrl/health"
