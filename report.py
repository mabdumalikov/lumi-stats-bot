#!/usr/bin/env python3
"""
Sends the Lumi Knows That YouTube report to Telegram.
Run by GitHub Actions 3 times a day (see .github/workflows/report.yml).
Secrets (GitHub repo -> Settings -> Secrets and variables -> Actions):
  BOT_TOKEN, OWNER_CHAT_ID, YOUTUBE_API_KEY
"""
import html
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx

TOKEN = os.environ["BOT_TOKEN"].strip()
OWNER = os.environ["OWNER_CHAT_ID"].strip()
YT_KEY = os.environ["YOUTUBE_API_KEY"].strip()
YT_CHANNEL = (os.getenv("YOUTUBE_CHANNEL") or "@LumiKnowsThat").strip()
TZ = ZoneInfo((os.getenv("TIMEZONE") or "Asia/Tashkent").strip())
STATS_FILE = Path(__file__).resolve().parent / "data" / "last_report.json"
YT_API = "https://www.googleapis.com/youtube/v3/"


def now() -> str:
    return datetime.now(TZ).replace(tzinfo=None).isoformat(timespec="seconds")


def yt_get(c: httpx.Client, path: str, **params) -> dict:
    params["key"] = YT_KEY
    r = c.get(YT_API + path, params=params, timeout=30)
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


def fetch_youtube() -> dict:
    with httpx.Client() as c:
        d = yt_get(c, "channels", part="snippet,statistics,contentDetails", **channel_params())
        if not d.get("items"):
            raise RuntimeError(f"YouTube channel {YT_CHANNEL} was not found.")
        it = d["items"][0]
        uploads = it["contentDetails"]["relatedPlaylists"]["uploads"]
        pl = yt_get(c, "playlistItems", part="contentDetails", playlistId=uploads, maxResults=10)
        ids = [x["contentDetails"]["videoId"] for x in pl.get("items", [])]
        recent = []
        if ids:
            v = yt_get(c, "videos", part="snippet,statistics", id=",".join(ids))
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


def send(text: str, parse_html: bool = True) -> None:
    data = {"chat_id": OWNER, "text": text, "disable_web_page_preview": True}
    if parse_html:
        data["parse_mode"] = "HTML"
    r = httpx.post(f"https://api.telegram.org/bot{TOKEN}/sendMessage", data=data, timeout=60)
    if not r.json().get("ok"):
        raise RuntimeError(f"Telegram refused the message: {r.json().get('description')}")


def main() -> None:
    try:
        cur = fetch_youtube()
    except Exception as e:
        send(f"❌ Couldn't get YouTube stats for the scheduled report: {e}", parse_html=False)
        sys.exit(1)
    base = json.loads(STATS_FILE.read_text("utf-8")) if STATS_FILE.exists() else None
    heading = sys.argv[1] if len(sys.argv) > 1 and sys.argv[1] else report_name()
    send(format_stats(cur, base, heading))
    STATS_FILE.parent.mkdir(exist_ok=True)
    STATS_FILE.write_text(json.dumps(cur, indent=2, ensure_ascii=False), "utf-8")
    print("Report sent.")


if __name__ == "__main__":
    main()
