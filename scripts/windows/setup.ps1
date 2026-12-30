$ErrorActionPreference = "Stop"
Set-Location (Split-Path (Split-Path $PSScriptRoot -Parent) -Parent)
if (-not (Test-Path .env)) {
  Copy-Item .env.example .env
  $bytes = New-Object byte[] 24
  [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
  $token = [Convert]::ToBase64String($bytes)
  (Get-Content .env) `
    -replace "change-me-internal-token", $token `
    -replace "change-me-n8n-webhook-token", $token `
    -replace "change-me-n8n-encryption-key", $token `
    -replace "change-me-n8n-owner-password", ("P" + $token.Substring(0, 12) + "!") |
    Set-Content .env
  Write-Host "Created .env with local secrets."
}
@(
  "data\app", "data\n8n", "data\qdrant", "data\ollama", "data\speech", "data\app\books", "data\app\pages"
) | ForEach-Object { New-Item -ItemType Directory -Force -Path $_ | Out-Null }
Write-Host "Setup folders ready. Next: .\scripts\windows\doctor.ps1 then .\scripts\windows\start.ps1"
Write-Host "Do not download models until you confirm. Use .\scripts\windows\download-models.ps1 after approval."
