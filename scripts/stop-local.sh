#!/usr/bin/env bash
set -euo pipefail
for f in /tmp/harts_backend.pid /tmp/harts_frontend.pid; do
  if [[ -f "$f" ]]; then
    kill "$(cat "$f")" 2>/dev/null || true
    rm -f "$f"
  fi
done
echo "Stopped Harts local backend and frontend."
