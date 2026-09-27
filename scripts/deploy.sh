#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
git fetch origin main
OLD=$(git rev-parse HEAD)
git pull --ff-only origin main
docker compose build --pull
docker compose up -d
sleep 10
if ! curl -fsS http://127.0.0.1:8080/health >/dev/null; then
  echo "Healthcheck failed; rolling back to $OLD"
  git reset --hard "$OLD"
  docker compose up -d --build
  exit 1
fi
echo "Deployment healthy: $(git rev-parse --short HEAD)"
