param(
    [Parameter(Mandatory = $false)][string]$ResourceGroup = "rg-validedi-prod",
    [Parameter(Mandatory = $false)][string]$Location = "eastus",
    [Parameter(Mandatory = $false)][string]$EnvironmentName = "validedi-env",
    [Parameter(Mandatory = $false)][string]$AppName = "validedi-api",
    [Parameter(Mandatory = $false)][string]$ApiKey = "change-me-now",
    [Parameter(Mandatory = $false)][int]$MinReplicas = 1,
    [Parameter(Mandatory = $false)][int]$MaxReplicas = 3
)

$ErrorActionPreference = "Stop"

function Invoke-Az {
    param(
        [Parameter(Mandatory = $true)][string[]]$Arguments
    )

    & az @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "Azure CLI command failed: az $($Arguments -join ' ')"
    }
}

Write-Host "Checking Azure CLI availability..."
Invoke-Az -Arguments @("version") | Out-Null

Write-Host "Installing/updating Azure Container Apps extension..."
Invoke-Az -Arguments @("extension", "add", "--name", "containerapp", "--upgrade", "--allow-preview", "true") | Out-Null

Write-Host "Registering required Azure providers..."
Invoke-Az -Arguments @("provider", "register", "--namespace", "Microsoft.App", "--wait") | Out-Null
Invoke-Az -Arguments @("provider", "register", "--namespace", "Microsoft.OperationalInsights", "--wait") | Out-Null

Write-Host "Creating or updating resource group..."
$rgExists = az group exists --name $ResourceGroup --output tsv
if ($LASTEXITCODE -ne 0) {
    throw "Failed to check whether resource group exists."
}

if ($rgExists -eq "true") {
    Write-Host "Resource group '$ResourceGroup' already exists. Skipping create."
}
else {
    Invoke-Az -Arguments @("group", "create", "--name", $ResourceGroup, "--location", $Location) | Out-Null
}

Write-Host "Deploying container app from current directory..."
Invoke-Az -Arguments @(
    "containerapp", "up",
    "--name", $AppName,
    "--resource-group", $ResourceGroup,
    "--location", $Location,
    "--environment", $EnvironmentName,
    "--source", ".",
    "--target-port", "8000",
    "--ingress", "external"
) | Out-Null

Write-Host "Applying replica scale settings..."
Invoke-Az -Arguments @(
    "containerapp", "update",
    "--name", $AppName,
    "--resource-group", $ResourceGroup,
    "--min-replicas", "$MinReplicas",
    "--max-replicas", "$MaxReplicas"
) | Out-Null

Write-Host "Saving API key as a secret..."
Invoke-Az -Arguments @(
    "containerapp", "secret", "set",
    "--name", $AppName,
    "--resource-group", $ResourceGroup,
    "--secrets", "service-api-key=$ApiKey"
) | Out-Null

Write-Host "Wiring secret to SERVICE_API_KEY environment variable..."
Invoke-Az -Arguments @(
    "containerapp", "update",
    "--name", $AppName,
    "--resource-group", $ResourceGroup,
    "--set-env-vars", "SERVICE_API_KEY=secretref:service-api-key"
) | Out-Null

$fqdn = az containerapp show --name $AppName --resource-group $ResourceGroup --query properties.configuration.ingress.fqdn --output tsv
if ($LASTEXITCODE -ne 0) {
    throw "Failed to fetch container app FQDN."
}
if (-not $fqdn) {
    throw "Container app FQDN is empty. Deployment is incomplete."
}

Write-Host ""
Write-Host "Deployment complete"
Write-Host "Base URL   : https://$fqdn"
Write-Host "Health URL : https://$fqdn/health"
Write-Host "Process URL: https://$fqdn/v1/edi/process"
