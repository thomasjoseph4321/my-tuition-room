$ErrorActionPreference = "Stop"
Set-Location (Split-Path (Split-Path $PSScriptRoot -Parent) -Parent)
Write-Host "This downloads large models into D:\Class\data\ollama and speech caches."
Write-Host "LLM: qwen2.5:7b-instruct-q4_K_M (~4.7 GB)"
Write-Host "Embeddings: bge-m3 (~1.2 GB)"
Write-Host "Whisper small and MMS-TTS voices download on first speech use."
$ok = Read-Host "Type YES to download Ollama models"
if ($ok -ne "YES") { Write-Host "Cancelled."; exit 1 }
docker compose --profile init run --rm init-models
Write-Host "Ollama models requested. Verify with: docker compose exec ollama ollama list"
