$ErrorActionPreference = "Stop"
Set-Location (Split-Path (Split-Path $PSScriptRoot -Parent) -Parent)
if (-not (Test-Path .env)) { & "$PSScriptRoot\setup.ps1" }
docker compose up -d --build
Write-Host "Classroom: http://127.0.0.1:8080"
Write-Host "n8n admin is unpublished unless you add docker-compose.n8n-admin.yml"
