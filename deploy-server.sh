#!/bin/bash
# Deploy Crypto AI Agent to Ubuntu VPS (1GB RAM optimized)
# Run: bash deploy-server.sh

set -e

APP_DIR="/opt/crypto-ai-agent"
APP_USER="botuser"

echo "=========================================="
echo "  Crypto AI Agent — Server Deploy"
echo "=========================================="

# 1. System update & dependencies
echo "[1/7] Installing system dependencies..."
apt-get update -qq
apt-get install -y -qq python3.11 python3.11-venv python3.11-dev python3-pip unzip > /dev/null 2>&1 || {
    apt-get install -y -qq python3 python3-venv python3-dev python3-pip unzip > /dev/null 2>&1
}

# 2. Create app user (no login shell)
echo "[2/7] Creating app user..."
id -u $APP_USER &>/dev/null || useradd -r -s /bin/false -m -d /home/$APP_USER $APP_USER

# 3. Setup app directory
echo "[3/7] Setting up app directory..."
mkdir -p $APP_DIR/data
cp -r bot/ $APP_DIR/
cp requirements.txt $APP_DIR/
cp .env $APP_DIR/
cp login.py $APP_DIR/ 2>/dev/null || true

if [ -f data/userbot.session ]; then
    cp data/userbot.session $APP_DIR/data/
    echo "    ✓ Telethon session copied"
else
    echo "    ⚠ No userbot.session found — copy it manually!"
fi

if [ -f data/bot.db ]; then
    cp data/bot.db $APP_DIR/data/
    echo "    ✓ Database copied"
fi

# 4. Create virtual environment
echo "[4/7] Creating Python venv..."
cd $APP_DIR
PYTHON_BIN=$(command -v python3.11 || command -v python3)
$PYTHON_BIN -m venv venv
source venv/bin/activate
pip install --upgrade pip -q
pip install -r requirements.txt -q
echo "    ✓ Dependencies installed"

# 5. Set permissions
echo "[5/7] Setting permissions..."
chown -R $APP_USER:$APP_USER $APP_DIR
chmod 600 $APP_DIR/.env
chmod 600 $APP_DIR/data/userbot.session 2>/dev/null || true

# 6. Create systemd service
echo "[6/7] Creating systemd service..."
cat > /etc/systemd/system/crypto-ai-agent.service << 'SERVICEEOF'
[Unit]
Description=Crypto AI Agent Telegram Bot
After=network.target

[Service]
Type=simple
User=botuser
Group=botuser
WorkingDirectory=/opt/crypto-ai-agent
ExecStart=/opt/crypto-ai-agent/venv/bin/python -m bot.main
Restart=always
RestartSec=10

# Environment
EnvironmentFile=/opt/crypto-ai-agent/.env

# Resource limits for 1GB VPS
MemoryMax=512M
CPUQuota=80%

# Logging
StandardOutput=journal
StandardError=journal
SyslogIdentifier=crypto-ai-agent

[Install]
WantedBy=multi-user.target
SERVICEEOF

systemctl daemon-reload
systemctl enable crypto-ai-agent

# 7. Start
echo "[7/7] Starting bot..."
systemctl start crypto-ai-agent
sleep 3

if systemctl is-active --quiet crypto-ai-agent; then
    echo ""
    echo "=========================================="
    echo "  ✅ Deploy successful!"
    echo "=========================================="
    echo ""
    echo "  Useful commands:"
    echo "    systemctl status crypto-ai-agent   — status"
    echo "    journalctl -u crypto-ai-agent -f   — live logs"
    echo "    systemctl restart crypto-ai-agent   — restart"
    echo "    systemctl stop crypto-ai-agent      — stop"
    echo ""
else
    echo ""
    echo "  ❌ Bot failed to start. Check logs:"
    echo "    journalctl -u crypto-ai-agent -n 50"
    echo ""
fi
