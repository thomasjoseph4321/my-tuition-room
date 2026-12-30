#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
if [[ ! -f .env ]]; then cp .env.example .env; fi
# Reuse existing images. Run "./scripts/linux/start.sh --build" after changing the code.
docker compose up -d "$@"
echo "Classroom: http://127.0.0.1:8080"
