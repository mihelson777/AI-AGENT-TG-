#!/bin/bash
# Quick deploy script for Crypto AI Agent
# Usage: scp this project to server, then run: bash deploy.sh

set -e

echo "=== Crypto AI Agent — Deploy ==="

# Check Docker
if ! command -v docker &> /dev/null; then
    echo "Installing Docker..."
    curl -fsSL https://get.docker.com | sh
    sudo systemctl enable docker
    sudo systemctl start docker
fi

if ! command -v docker compose &> /dev/null; then
    echo "ERROR: docker compose not found. Install Docker Compose v2."
    exit 1
fi

# Create data dir
mkdir -p data

# Check required files
if [ ! -f ".env" ]; then
    echo "ERROR: .env file not found! Copy .env.example and fill in your values."
    exit 1
fi

if [ ! -f "data/userbot.session" ]; then
    echo ""
    echo "WARNING: data/userbot.session not found!"
    echo "You need to copy it from your local machine:"
    echo "  scp data/userbot.session user@server:$(pwd)/data/"
    echo ""
    echo "Or run login on the server:"
    echo "  docker compose run --rm bot python login.py"
    echo ""
    read -p "Continue without session? (y/N) " -n 1 -r
    echo
    if [[ ! $REPLY =~ ^[Yy]$ ]]; then
        exit 1
    fi
fi

echo ""
echo "Building and starting..."
docker compose up -d --build

echo ""
echo "=== Done! ==="
echo "View logs:    docker compose logs -f"
echo "Stop:         docker compose down"
echo "Restart:      docker compose restart"
