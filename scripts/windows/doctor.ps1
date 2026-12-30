$ErrorActionPreference = "Continue"
Write-Host "=== My Tuition Room doctor ==="
Write-Host "Date: $(Get-Date -Format o)"
Write-Host "`n-- Windows RAM --"
$os = Get-CimInstance Win32_OperatingSystem
"Total MB: $([math]::Round($os.TotalVisibleMemorySize/1024,0))"
"Free MB:  $([math]::Round($os.FreePhysicalMemory/1024,0))"
Write-Host "`n-- GPU --"
nvidia-smi
Write-Host "`n-- WSL --"
wsl --status
wsl -l -v
if (Test-Path "$env:USERPROFILE\.wslconfig") { Get-Content "$env:USERPROFILE\.wslconfig" } else { Write-Host "No .wslconfig (example in examples\wslconfig.example)" }
Write-Host "`n-- Disk --"
Get-PSDrive C,D | Select-Object Name, @{N='FreeGB';E={[math]::Round($_.Free/1GB,2)}}
Write-Host "`n-- Docker --"
docker version
docker compose version
Write-Host "`n-- Ports --"
Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue | Where-Object { $_.LocalPort -in 8080,5678,6333,11434,8090 } | Format-Table LocalAddress, LocalPort
Write-Host "`n-- Compose services --"
try { docker compose ps } catch { Write-Host "Compose not running" }
Write-Host "`nDoctor finished. GPU-in-container checks require a running NVIDIA container."
