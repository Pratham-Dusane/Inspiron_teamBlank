# ValidEDI Azure Microservice (for n8n)

This project deploys your ValidEDI Python logic as a public Azure microservice so n8n can call it instead of localhost.

## What this service does

- Accepts raw EDI text over HTTP
- Parses and validates with validedi 0.3.0
- Returns transaction type, validation status, errors, and extracted business data
- Supports 837P, 837I, 835, and 834 via validedi extract functions

## Project files

- app/main.py: FastAPI app and endpoints
- requirements.txt: Python dependencies
- Dockerfile: Container build instructions
- deploy-azure.ps1: One-command Azure deployment script

## Endpoints

- GET /health
- POST /v1/edi/process
- POST /v1/edi/process-file

## Exact deployment steps (Windows PowerShell)

### 1) Prerequisites

Install these tools:

- Azure CLI
- Docker Desktop (must be running)
- An active Azure subscription

### 2) Sign in to Azure

Run:

```powershell
az login
az account set --subscription "<YOUR_SUBSCRIPTION_NAME_OR_ID>"
```

### 3) Open this project folder in PowerShell

Run:

```powershell
cd d:\inspironn8n
```

### 4) Deploy the microservice to Azure Container Apps

Run:

```powershell
.\deploy-azure.ps1 -ResourceGroup "rg-validedi-prod" -Location "eastus" -EnvironmentName "validedi-env" -AppName "validedi-api" -ApiKey "replace-with-strong-key"
```

The script will print your public URL at the end.

### 5) Verify service health

Replace <FQDN> with script output and run:

```powershell
Invoke-RestMethod -Method Get -Uri "https://<FQDN>/health"
```

Expected response:

```json
{"status":"ok"}
```

### 6) Test EDI processing endpoint manually

Run:

```powershell
$headers = @{
  "x-api-key" = "replace-with-strong-key"
  "Content-Type" = "application/json"
}

$body = @{
  edi_content = "ISA*00*          *00*          *ZZ*SENDER*ZZ*RECEIVER*240101*1200*^*00501*000000001*1*P*:~GS*HC*SENDER*RECEIVER*20240101*1200*1*X*005010X222A1~ST*837*0001*005010X222A1~SE*3*0001~GE*1*1~IEA*1*000000001~"
  include_raw = $false
  include_validation_errors = $true
  strict = $false
} | ConvertTo-Json

Invoke-RestMethod -Method Post -Uri "https://<FQDN>/v1/edi/process" -Headers $headers -Body $body
```

## n8n setup (replace localhost)

In your HTTP Request node that currently calls localhost:

- Method: POST
- URL: https://<FQDN>/v1/edi/process
- Authentication: None
- Send Headers: On
- Header 1 Name: x-api-key
- Header 1 Value: replace-with-strong-key
- Header 2 Name: Content-Type
- Header 2 Value: application/json
- Send Body: On
- Body Content Type: JSON

Body example for n8n:

```json
{
  "edi_content": "={{ $json.body.edi_content || $json.edi_content || $json.raw_edi }}",
  "include_raw": false,
  "include_validation_errors": true,
  "strict": false
}
```

## IF node condition in n8n

Use this expression to branch success/failure:

- Left value: `={{ $json.is_valid }}`
- Operation: is true

Then your true branch can continue to your next HTTP/Twilio node, and false branch can send failure SMS with validation errors.

## Suggested production settings

- Keep strict=false in n8n unless you want failed validation to return HTTP 422
- Set min replicas to 1 for low latency (change in deploy script if needed)
- Rotate API key periodically
- Keep include_raw=false unless debugging

## Useful Azure commands

Get current app URL:

```powershell
az containerapp show --name validedi-api --resource-group rg-validedi-prod --query properties.configuration.ingress.fqdn -o tsv
```

Update API key later:

```powershell
az containerapp secret set --name validedi-api --resource-group rg-validedi-prod --secrets service-api-key=<NEW_KEY>
az containerapp update --name validedi-api --resource-group rg-validedi-prod --set-env-vars "SERVICE_API_KEY=secretref:service-api-key"
```
