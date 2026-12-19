#!/bin/bash
# Run on the Oracle server inside the lumi-stats-bot folder:  bash setup.sh
set -e
cd "$(dirname "$0")"
sudo apt-get update -y
sudo apt-get install -y python3-venv python3-pip
python3 -m venv venv
venv/bin/pip install -q -r requirements.txt
if [ ! -f .env ]; then cp .env.example .env; fi
sudo cp lumi-stats.service /etc/systemd/system/lumi-stats.service
sudo systemctl daemon-reload
sudo systemctl enable lumi-stats
echo
echo "Now fill in your keys:  nano .env"
echo "Then start the bot:     sudo systemctl restart lumi-stats"
