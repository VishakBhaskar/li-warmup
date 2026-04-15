#!/bin/bash
# LinkedIn Warmup Worker — Lubuntu Setup Script

set -e

echo "=== Installing system dependencies ==="
sudo apt update
sudo apt install -y python3.11 python3.11-venv python3-pip xdg-utils

echo "=== Creating swap file (4GB) ==="
if [ ! -f /swapfile ]; then
  sudo fallocate -l 4G /swapfile
  sudo chmod 600 /swapfile
  sudo mkswap /swapfile
  sudo swapon /swapfile
  echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
  echo 'vm.swappiness=10' | sudo tee -a /etc/sysctl.d/99-swappiness.conf
  sudo sysctl vm.swappiness=10
fi

echo "=== Setting up Python virtual environment ==="
python3.11 -m venv ~/.warmup-venv
source ~/.warmup-venv/bin/activate
pip install -r requirements.txt
playwright install chromium
playwright install-deps

echo "=== Creating systemd service ==="
sudo tee /etc/systemd/system/warmup-worker.service << EOF
[Unit]
Description=LinkedIn Warmup Worker
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=$USER
WorkingDirectory=$(pwd)
Environment=DISPLAY=:0
EnvironmentFile=$(pwd)/.env
ExecStart=$(realpath ~/.warmup-venv/bin/python) -m worker.main
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
EOF

echo "=== Configuring auto-login ==="
sudo mkdir -p /etc/sddm.conf.d
sudo tee /etc/sddm.conf.d/autologin.conf << EOF
[Autologin]
User=$USER
Session=Lubuntu
Relogin=true
EOF

echo "=== Setup complete! ==="
echo "1. Install Multilogin X agent manually"
echo "2. Create .env file with your configuration:"
echo "   CLOUD_WS_URL=wss://your-app.up.railway.app/ws/worker?token=YOUR_SECRET"
echo "   MULTILOGIN_EMAIL=your@email.com"
echo "   MULTILOGIN_PASSWORD=your-password"
echo "3. Run: sudo systemctl enable --now warmup-worker"
