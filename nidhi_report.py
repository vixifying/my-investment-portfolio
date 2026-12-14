import html
import json
import os
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import requests
from google import genai

HOLDINGS_FILE = "final_holdings.json"
MODEL_ID = os.environ.get("GEMINI_MODEL", "gemini-4-hydrogen")
GEMINI_API_KEY = os.environ["GEMINI_API_KEY"]
TELEGRAM_BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
TELEGRAM_CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]

# NSE Equity Holidays (update annually from nseindia.com)
NSE_HOLIDAYS = {
    "2026-12-25",  # Christmas
    "2027-01-26",  # Republic Day
}


def load_holdings(path: str) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def fetch_google_news_rss(query: str, max_items: int = 8) -> list[str]:
    encoded = urllib.parse.quote(query)
    url = (
        f"https://news.google.com/rss/search?"
        f"q={encoded}+when:1d&hl=en-IN&gl=IN&ceid=IN:en"
    )
    try:
        resp = requests.get(url, timeout=15, headers={"User-Agent": "Mozilla/5.0"})
        resp.raise_for_status()
        root = ET.fromstring(resp.content)
        items = []
        for item in root.findall(".//item")[:max_items]:
            title = item.findtext("title", "").strip()
            pub_date = item.findtext("pubDate", "").strip()
            if title:
                items.append(f"- {title} ({pub_date})")
        return items
    except Exception as e:
        return [f"- [Feed fetch error for '{query}': {e}]"]


def get_sip_status(sips: list[dict], now_ist: datetime) -> tuple[str, str]:
    day_num = now_ist.day
    weekday = now_ist.weekday()  # 0 = Monday
    due_items = []
    total_amt = 0

    for sip in sips:
        sched = sip.get("Schedule", "")
        date_str = str(sip.get("Date", ""))
        sip_type = sip.get("Type", "")
        amt = sip.get("Amount", 0)
        name = sip.get("Name", "")

        is_due = False
        if sched == "Weekly" and date_str == "Mondays" and weekday == 0:
            is_due = True
        elif sched == "Monthly" and date_str.rstrip("stndrh") == str(day_num):
            is_due = True

        if is_due:
            if sip_type == "Amount":
                due_items.append(f"{name}(₹{amt:,})")
                total_amt += amt
            else:
                due_items.append(f"{name}({amt}Qty)")

    if due_items:
        amt_str = f"₹{total_amt:,}" if total_amt > 0 else "₹0 (Qty-based)"
        return ", ".join(due_items), amt_str

    # Find next upcoming SIP date (check next 31 days)
    for offset in range(1, 32):
        future = now_ist + timedelta(days=offset)
        f_day, f_wd = future.day, future.weekday()
        upcoming = []
        for sip in sips:
            sched = sip.get("Schedule", "")
            date_str = str(sip.get("Date", ""))
            if (sched == "Weekly" and date_str == "Mondays" and f_wd == 0) or (
                sched == "Monthly" and date_str.rstrip("stndrh") == str(f_day)
            ):
                label = (
                    f"{sip['Name']}(₹{sip['Amount']:,})"
                    if sip.get("Type") == "Amount"
                    else f"{sip['Name']}({sip['Amount']}Qty)"
                )
                upcoming.append(label)
        if upcoming:
            next_date = future.strftime("%a, %d %b %Y")
            return f"None today (Next: {next_date} - {', '.join(upcoming)})", "₹0"

    return "None today", "₹0"


def get_fd_alerts(fds: list[dict], now_ist: datetime, window_days: int = 15) -> str:
    today = now_ist.date()
    alerts = []
    for fd in fds:
        mat_str = fd.get("Mat Date", "")
        try:
            mat_date = datetime.strptime(mat_str, "%Y-%m-%d").date()
            days_left = (mat_date - today).days
            if 0 <= days_left <= window_days:
                alerts.append(
                    f"{fd['FD Name']} matures {mat_str} "
                    f"(₹{fd['Inv amt']:,} @ {fd['Int.']}%)"
                )
        except ValueError:
            continue
    return "; ".join(alerts) if alerts else "None"


def gather_live_news(holdings: dict) -> str:
    market_news = fetch_google_news_rss(
        '"GIFT Nifty" OR "Nifty 50" OR "Sensex" pre-market India', max_items=8
    )
    corp_actions = fetch_google_news_rss
