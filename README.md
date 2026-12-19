# Lumi stats bot

Sends YouTube channel reports for Lumi Knows That 3 times a day and answers /stats, 24/7.
Runs on an Oracle Cloud Always Free server. Settings go in `.env` (copy from `.env.example`; never commit `.env`).

- First setup on the server: `bash setup.sh`, then `nano .env`, then `sudo systemctl restart lumi-stats`
- Update after pushing to GitHub: `bash update.sh`
- Logs: `journalctl -u lumi-stats -f`
