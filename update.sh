#!/bin/bash
# Pull the newest code from GitHub and restart:  bash update.sh
cd "$(dirname "$0")" && git pull && venv/bin/pip install -q -r requirements.txt && sudo systemctl restart lumi-stats && echo "Updated and restarted."
