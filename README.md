# 📊 Lumi Stats Bot

Sends reports about the YouTube channel [Lumi Knows That](https://www.youtube.com/@LumiKnowsThat) to Telegram three times a day.

It runs on GitHub Actions, so it needs no server and costs nothing.

## How it works

1. GitHub Actions starts [`report.py`](report.py) at about 09:00, 15:00 and 21:00 Tashkent time.
2. The script reads the channel's numbers from the YouTube Data API.
3. It compares them with the last report, saved in [`data/last_report.json`](data), and sends the changes to Telegram.
4. The new numbers are committed back to the repo for next time.

## Security

- The bot token, chat ID and API key are stored as encrypted GitHub Actions secrets, never in the code.
- `.env` is ignored by Git, and [`.env.example`](.env.example) shows only the names of the settings.
- Reports go to one Telegram chat: the owner's.

## Set it up for your own channel

1. Fork this repo and create a bot with [@BotFather](https://t.me/BotFather).
2. Get a free [YouTube Data API key](https://console.cloud.google.com/apis/library/youtube.googleapis.com).
3. In **Settings > Secrets and variables > Actions**, add `BOT_TOKEN`, `OWNER_CHAT_ID` and `YOUTUBE_API_KEY`.
4. Change the default channel in `report.py`.
5. Open **Actions > Channel report > Run workflow** to get your first report.

## Optional: an always-on bot

`stats_bot.py` also answers `/stats` at any time, but it needs a Linux server. Run `bash setup.sh`, fill in `.env`, then run `sudo systemctl restart lumi-stats`.

## Built with

Python, httpx, python-telegram-bot, the YouTube Data API and GitHub Actions.
