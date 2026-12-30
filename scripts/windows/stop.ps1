$ErrorActionPreference = "Stop"
Set-Location (Split-Path (Split-Path $PSScriptRoot -Parent) -Parent)
docker compose stop
Write-Host "Services stopped. Volumes and bind-mounted data were kept."
