$ErrorActionPreference = "Stop"
Write-Host "CUDA smoke test downloads nvidia/cuda:12.6.3-base-ubuntu22.04 and runs nvidia-smi inside it."
$ok = Read-Host "Type YES to download the CUDA smoke image"
if ($ok -ne "YES") { Write-Host "Cancelled."; exit 1 }
docker run --rm --gpus all nvidia/cuda:12.6.3-base-ubuntu22.04 nvidia-smi
