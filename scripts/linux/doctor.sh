#!/usr/bin/env bash
set -euo pipefail
nvidia-smi || true
docker version
docker compose version
free -h || true
