import json
import os
import requests
from datetime import datetime, timezone, timedelta

BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]

def fmt_inr(num):
    sign = "-" if num < 0 else ""
    s = f"{abs(num):.2f}"
    whole, dec = s.split(".")
    if len(whole) > 3:
        last3 = whole[-3:]
        rest = whole[:-3]
        groups = []
        while len(rest) > 2:
            groups.insert(0, rest[-2:])
            rest = rest[:-2]
        if rest:
            groups.insert(0, rest)
        whole = ",".join(groups) + "," + last3
    return f"₹{sign}{whole}.{dec}"

def fmt_pct(num):
    sign = "+" if num > 0 else ""
    return f"{sign}{num:.2f}%"

def is_last_weekday_of_month(dt):
    nxt = dt + timedelta(days=1)
    while nxt.weekday() >= 5:
        nxt += timedelta(days=1)
    return nxt.month != dt.month

def build_report(data):
    s = data["summary"]
    tot = s["total"]
    rows = [
        ("Stocks", "Stocks", s["stocks"]),
        ("Mutual Funds", "Mutual Funds", s["mf"]),
        ("ETFs/SGBs/REITs/INVITs", "ETFs/SGBs", s["etf_sgb"]),
        ("NPS/EPF/PPF", "NPS/EPF/PPF", s["nps_epf_ppf"]),
        ("Other (LIC + FDs)", "Other (LIC)", s["other"]),
    ]

    sep = "=" * 38
    dash = "-" * 38

    out = [
        "📊 VRIDHI PORTFOLIO REPORT",
        sep,
        "TOTAL PORTFOLIO",
        f"  Invested : {fmt_inr(tot['invested'])}",
        f"  Current  : {fmt_inr(tot['current'])}",
        f"  PnL      : {fmt_inr(tot['pnl'])} ({fmt_pct(tot['pnl_pct'])})",
        f"  Today    : {fmt_inr(tot['today_pnl'])} ({fmt_pct(tot['today_pnl_pct'])})",
        sep,
    ]

    for idx, (label, _, b) in enumerate(rows, 1):
        out.extend([
            "",
            f"{idx}. {label}",
            f"   Invested : {fmt_inr(b['invested'])}",
            f"   Current  : {fmt_inr(b['current'])}",
            f"   PnL      : {fmt_inr(b['pnl'])} ({fmt_pct(b['pnl_pct'])})",
            f"   Today    : {fmt_inr(b['today_pnl'])} ({fmt_pct(b['today_pnl_pct'])})",
        ])

    ist = timezone(timedelta(hours=5, minutes=30))
    now = datetime.now(ist)
    if now.weekday() == 4 or is_last_weekday_of_month(now):
        out.extend(["", dash, "ASSET ALLOCATION (Weekly / Monthly)"])
        for _, short_label, b in rows:
            inv_p = (b["invested"] / tot["invested"] * 100) if tot["invested"] else 0
            cur_p = (b["current"] / tot["current"] * 100) if tot["current"] else 0
            out.append(f"  {short_label:<12} : {cur_p:5.2f}% (Inv: {inv_p:5.2f}%)")

    out.extend([dash, f"Updated: {data['updated_at']}"])
    return "<pre>" + "\n".join(out) + "</pre>"

def main():
    with open("daily_prices.json", "r", encoding="utf-8") as f:
        data = json.load(f)

    msg = build_report(data)
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    res = requests.post(
        url,
        json={"chat_id": CHAT_ID, "text": msg, "parse_mode": "HTML"},
        timeout=15,
    )
    res.raise_for_status()
    print("Telegram message sent successfully.")

if __name__ == "__main__":
    main()
