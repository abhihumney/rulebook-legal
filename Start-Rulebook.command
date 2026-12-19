#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

echo "========================================"
echo "  Rulebook - Starting Local Workspace"
echo "========================================"
echo ""

if ! command -v docker >/dev/null 2>&1; then
  echo "Docker is not installed on this Mac yet."
  echo "Opening the Docker Desktop download page in your browser..."
  open "https://www.docker.com/products/docker-desktop/" || true
  echo ""
  echo "Install Docker Desktop, open it once, then double-click Start-Rulebook.command again."
  read -r -p "Press Return to close this window..." _
  exit 1
fi

if ! docker info >/dev/null 2>&1; then
  echo "Docker is installed but not running yet. Starting it now..."
  if [ -d "/Applications/Docker.app" ] || open -Ra Docker >/dev/null 2>&1; then
    open -a Docker || true
  elif command -v colima >/dev/null 2>&1; then
    colima start || true
  else
    echo "Please open Docker Desktop (or Colima) manually, then double-click Start-Rulebook.command again."
    read -r -p "Press Return to close this window..." _
    exit 1
  fi

  echo "Waiting for Docker to finish starting..."
  docker_ready=0
  for _ in $(seq 1 60); do
    if docker info >/dev/null 2>&1; then
      docker_ready=1
      break
    fi
    sleep 2
  done
  if [ "$docker_ready" -ne 1 ]; then
    echo "Docker did not finish starting within 2 minutes."
    echo "Open Docker Desktop, wait until it shows 'Running', then try again."
    read -r -p "Press Return to close this window..." _
    exit 1
  fi
fi

echo "Building and starting Rulebook containers (no .env file editing needed)..."
docker compose up --build -d

echo "Waiting for Rulebook API (http://127.0.0.1:8000/healthz)..."
api_ready=0
for _ in $(seq 1 60); do
  if curl -fsS "http://127.0.0.1:8000/healthz" >/dev/null 2>&1; then
    api_ready=1
    break
  fi
  sleep 2
done
if [ "$api_ready" -ne 1 ]; then
  echo "Rulebook API did not respond in time. Run 'docker compose logs api' to inspect."
  read -r -p "Press Return to close this window..." _
  exit 1
fi

echo "Waiting for Rulebook Web UI (http://127.0.0.1:3000)..."
web_ready=0
for _ in $(seq 1 60); do
  code="$(curl -s -o /dev/null -w "%{http_code}" "http://127.0.0.1:3000" || true)"
  case "$code" in
    2*|3*)
      web_ready=1
      break
      ;;
  esac
  sleep 2
done
if [ "$web_ready" -ne 1 ]; then
  echo "Rulebook Web UI did not respond in time. Run 'docker compose logs web' to inspect."
  read -r -p "Press Return to close this window..." _
  exit 1
fi

echo ""
echo "Rulebook is running at http://localhost:3000"
echo "On your first visit, connect your AI model right in the browser (no .env editing needed)."
echo "When you are done, double-click Stop-Rulebook.command to shut it down cleanly."
echo ""
open "http://localhost:3000" || true

read -r -p "Press Return to close this window..." _
