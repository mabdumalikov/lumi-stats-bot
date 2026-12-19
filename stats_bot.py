#!/usr/bin/env python3
"""
Lumi stats bot: runs 24/7 on a server.
  /stats  -> YouTube channel stats right now
  Reports  -> sent automatically at the times in REPORT_TIMES
Settings live in .env next to this file.
"""
import html
import json
import logging
import os
import re
from datetime import datetime, time as dtime
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
from dotenv import load_dotenv
from telegram import Update
from telegram.constants import ParseMode
from telegram.ext import Application, CommandHandler, ContextTypes

BASE = Path(__file__).resolve().parent
load_dotenv(BASE / ".env")

TOKEN = os.getenv("BOT_TOKEN", "").strip()
OWNER = int((os.getenv("OWNER_CHAT_ID", "") or "0").strip() or 0)
YT_KEY = os.getenv("YOUTUBE_API_KEY", "").strip()
YT_CHANNEL = (os.getenv("YOUTUBE_CHANNEL", "") or "@LumiKnowsThat").strip()
TZ = ZoneInfo((os.getenv("TIMEZONE", "") or "Asia/Tashkent").strip())
REPORT_TIMES = (os.getenv("REPORT_TIMES", "") or "09:00,15:00,21:00").strip()
STATS_FILE = BASE / "stats.json"
PROFILE_PHOTO = BASE / "profile.jpg"
STATE_FILE = BASE / "state.json"
YT_API = "https://www.googleapis.com/youtube/v3/"

logging.basicConfig(format="%(asctime)s %(levelname)s %(message)s", level=logging.INFO)
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("lumi-stats")


def now() -> str:
    return datetime.now(TZ).replace(tzinfo=None).isoformat(timespec="seconds")


def is_owner(update: Update) -> bool:
    return bool(OWNER) and update.effective_user is not None and update.effective_user.id == OWNER


async def yt_get(client: httpx.AsyncClient, path: str, **params) -> dict:
    params["key"] = YT_KEY
    r = await client.get(YT_API + path, params=params, timeout=30)
    data = r.json()
    if r.status_code != 200:
        raise RuntimeError(data.get("error", {}).get("message", r.text[:200]))
    return data


def channel_params() -> dict:
    ch = YT_CHANNEL
    m = re.search(r"youtube\.com/(?:channel/(UC[\w\-]+)|(@[^/?#\s]+))", ch)
    if m:
        ch = m.group(1) or m.group(2)
    if re.fullmatch(r"UC[\w\-]{22}", ch):
        return {"id": ch}
    return {"forHandle": ch if ch.startswith("@") else "@" + ch}


async def fetch_youtube() -> dict:
    async with httpx.AsyncClient() as c:
        d = await yt_get(c, "channels", part="snippet,statistics,contentDetails", **channel_params())
        if not d.get("items"):
            raise RuntimeError(f"YouTube channel {YT_CHANNEL} was not found.")
        it = d["items"][0]
        uploads = it["contentDetails"]["relatedPlaylists"]["uploads"]
        pl = await yt_get(c, "playlistItems", part="contentDetails", playlistId=uploads, maxResults=10)
        ids = [x["contentDetails"]["videoId"] for x in pl.get("items", [])]
        recent = []
        if ids:
            v = await yt_get(c, "videos", part="snippet,statistics", id=",".join(ids))
            for x in v.get("items", []):
                st = x.get("statistics", {})
                recent.append({
                    "id": x["id"], "title": x["snippet"]["title"],
                    "published": x["snippet"]["publishedAt"],
                    "views": int(st.get("viewCount", 0)), "likes": int(st.get("likeCount", 0)),
                    "comments": int(st.get("commentCount", 0)),
                })
            recent.sort(key=lambda r: r["published"], reverse=True)
    s = it["statistics"]
    video_sum = sum(r["views"] for r in recent)
    return {
        "at": now(), "title": it["snippet"]["title"],
        "subs": None if s.get("hiddenSubscriberCount") else int(s.get("subscriberCount", 0)),
        "views": max(int(s.get("viewCount", 0)), video_sum), "videos": int(s.get("videoCount", 0)),
        "recent": recent,
    }


def _delta(new, old) -> str:
    if old is None or new is None or new == old:
        return ""
    return f"  <i>({'+' if new > old else ''}{new - old:,})</i>"


def _when(iso: str) -> str:
    try:
        return datetime.fromisoformat(iso).strftime("%a %d %b, %H:%M")
    except ValueError:
        return iso.replace("T", " ")[:16]


def report_name() -> str:
    h = datetime.now(TZ).hour
    return "🌅 Morning report" if h < 12 else "☀️ Afternoon report" if h < 18 else "🌙 Evening report"


def format_stats(cur: dict, base: dict | None, heading: str) -> str:
    e = html.escape
    base = base or {}
    old_vids = {v["id"]: v for v in base.get("recent", [])}
    subs = "hidden" if cur["subs"] is None else f"{cur['subs']:,}"
    lines = [
        f"<b>📊 {e(cur['title'])}</b>",
        f"<b>{e(heading)}</b> · {_when(cur['at'])}",
        "",
        "<b>Channel</b>",
        f"👥 Subscribers: <b>{subs}</b>{_delta(cur['subs'], base.get('subs'))}",
        f"👁 Total views: <b>{cur['views']:,}</b>{_delta(cur['views'], base.get('views'))}",
        f"🎬 Videos: <b>{cur['videos']:,}</b>{_delta(cur['videos'], base.get('videos'))}",
    ]
    if cur["recent"] and base:
        gains = [(v["views"] - old_vids[v["id"]]["views"], v) for v in cur["recent"] if v["id"] in old_vids]
        gains = [g for g in gains if g[0] > 0]
        total_gain = sum(g for g, _ in gains)
        lines += ["", "<b>Since last report</b>"]
        if gains:
            g, best = max(gains, key=lambda x: x[0])
            lines.append(f"📈 New views on recent videos: <b>+{total_gain:,}</b>")
            lines.append(f"🔥 Top video: {e(best['title'][:50])} <b>+{g:,}</b>")
        else:
            lines.append("😴 No new views on recent videos yet.")
    if cur["recent"]:
        lines += ["", "<b>Latest videos</b>"]
        for i, v in enumerate(cur["recent"][:5], 1):
            o = old_vids.get(v["id"], {})
            title = v["title"] if len(v["title"]) <= 55 else v["title"][:52] + "…"
            new_tag = " 🆕" if base and not o else ""
            lines.append(f"{i}. <a href=\"https://youtu.be/{v['id']}\">{e(title)}</a>{new_tag}")
            lines.append(
                f"     👁 {v['views']:,}{_delta(v['views'], o.get('views'))}  ·  "
                f"👍 {v['likes']:,}{_delta(v['likes'], o.get('likes'))}  ·  "
                f"💬 {v['comments']:,}{_delta(v['comments'], o.get('comments'))}"
            )
    if base.get("at") and base["at"][:16] != cur["at"][:16]:
        lines += ["", f"<i>Numbers in brackets = change since {_when(base['at'])}</i>"]
    return "\n".join(lines)


def load_baseline() -> dict | None:
    return json.loads(STATS_FILE.read_text("utf-8")) if STATS_FILE.exists() else None


async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not OWNER:
        await update.message.reply_text(
            f"Your chat ID is {update.effective_user.id}.\nPut it in .env as OWNER_CHAT_ID and restart the bot.")
        return
    if not is_owner(update):
        return
    await update.message.reply_text(
        f"📊 Lumi stats bot is running 24/7.\nReports arrive at {REPORT_TIMES.replace(',', ', ')} "
        f"({TZ.key}).\n\n/stats: channel stats right now")


async def cmd_stats(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_owner(update):
        return
    try:
        cur = await fetch_youtube()
    except Exception as e:
        log.exception("stats failed")
        await update.message.reply_text(f"❌ Couldn't get YouTube stats: {e}")
        return
    base = load_baseline()
    if base is None:
        STATS_FILE.write_text(json.dumps(cur, indent=2, ensure_ascii=False), "utf-8")
    await update.message.reply_text(format_stats(cur, base, "📍 Right now"), parse_mode=ParseMode.HTML,
                                    disable_web_page_preview=True)


async def scheduled_report(context: ContextTypes.DEFAULT_TYPE) -> None:
    try:
        cur = await fetch_youtube()
    except Exception as e:
        log.exception("report failed")
        await context.bot.send_message(OWNER, f"❌ Couldn't get YouTube stats for the scheduled report: {e}")
        return
    await context.bot.send_message(OWNER, format_stats(cur, load_baseline(), report_name()),
                                   parse_mode=ParseMode.HTML, disable_web_page_preview=True)
    STATS_FILE.write_text(json.dumps(cur, indent=2, ensure_ascii=False), "utf-8")


async def download_channel_picture() -> None:
    """Use the YouTube channel's own picture as the bot's profile photo."""
    async with httpx.AsyncClient(follow_redirects=True) as c:
        d = await yt_get(c, "channels", part="snippet", **channel_params())
        thumbs = d["items"][0]["snippet"]["thumbnails"]
        url = (thumbs.get("high") or thumbs.get("medium") or thumbs["default"])["url"]
        url = re.sub(r"=s\d+", "=s800", url)
        r = await c.get(url, timeout=60)
        r.raise_for_status()
    PROFILE_PHOTO.write_bytes(r.content)


async def sync_profile_photo(context: ContextTypes.DEFAULT_TYPE) -> None:
    if not PROFILE_PHOTO.exists() and YT_KEY:
        try:
            await download_channel_picture()
        except Exception as e:
            log.warning("Couldn't download the channel picture: %r", e)
    if not PROFILE_PHOTO.exists():
        return
    st = json.loads(STATE_FILE.read_text("utf-8")) if STATE_FILE.exists() else {}
    stamp = f"{PROFILE_PHOTO.stat().st_size}-{int(PROFILE_PHOTO.stat().st_mtime)}"
    if st.get("profile_photo") == stamp:
        return
    async with httpx.AsyncClient(timeout=120) as c:
        r = await c.post(
            f"https://api.telegram.org/bot{TOKEN}/setMyProfilePhoto",
            data={"photo": json.dumps({"type": "static", "photo": "attach://pic"})},
            files={"pic": ("profile.jpg", PROFILE_PHOTO.read_bytes(), "image/jpeg")},
        )
    res = r.json()
    if res.get("ok"):
        st["profile_photo"] = stamp
        STATE_FILE.write_text(json.dumps(st), "utf-8")
        log.info("Profile photo set")
    else:
        log.warning("Profile photo refused: %s", res.get("description"))


def main() -> None:
    if not TOKEN:
        raise SystemExit("BOT_TOKEN is missing in .env")
    app = Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler(["start", "help"], cmd_start))
    app.add_handler(CommandHandler("stats", cmd_stats))
    app.job_queue.run_once(sync_profile_photo, 5)
    if OWNER and YT_KEY:
        times = []
        for part in REPORT_TIMES.replace(";", ",").split(","):
            try:
                h, m = (int(x) for x in part.strip().split(":"))
                times.append(dtime(h, m, tzinfo=TZ))
            except ValueError:
                continue
        for t in times:
            app.job_queue.run_daily(scheduled_report, time=t)
        log.info("Reports at %s %s", ", ".join(t.strftime("%H:%M") for t in times), TZ.key)
    else:
        log.warning("Set OWNER_CHAT_ID and YOUTUBE_API_KEY in .env to get reports")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
