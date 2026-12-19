#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

echo "Stopping Rulebook containers (your Playbook, reviews, and AI settings are preserved)..."
docker compose down

echo ""
echo "Rulebook is stopped. Double-click Start-Rulebook.command anytime to start it again."
read -r -p "Press Return to close this window..." _
