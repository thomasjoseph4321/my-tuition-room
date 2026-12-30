#!/usr/bin/env bash
# Open the start/stop page, starting its helper if needed.
cd "$(dirname "$0")"
URL=http://127.0.0.1:8079
if ! curl -sf -m 2 "$URL/ping" >/dev/null; then
  setsid -f /usr/bin/python3 launcher.py >"${XDG_RUNTIME_DIR:-/tmp}/tuition-launcher.log" 2>&1 </dev/null
  for _ in $(seq 25); do curl -sf -m 1 "$URL/ping" >/dev/null && break; sleep 0.2; done
fi
[[ "${1:-}" == "--no-browser" ]] || exec xdg-open "$URL/"
