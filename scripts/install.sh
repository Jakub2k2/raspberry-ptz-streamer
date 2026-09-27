#!/usr/bin/env bash
set -euo pipefail
if [ "$(id -u)" -eq 0 ]; then echo "Run as normal sudo-capable user, not root."; exit 1; fi
sudo apt update
sudo apt install -y git docker.io docker-compose-plugin avahi-daemon
sudo systemctl enable --now docker avahi-daemon
sudo usermod -aG docker "$USER"
echo "Copy .env.example to .env, configure it, then log out/in and run: docker compose up -d --build"
