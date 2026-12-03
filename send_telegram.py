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

def is_last_weekday_of_month(dt):
    nxt = dt + timedelta(days=1)
    while nxt.weekday() >= 5:  # skip Sat/Sun
        nxt += timedelta(days=1)
    return nxt.month != dt.month

def build_report(data):
    s = data["summary"]
    rows = [
        ("Stocks:", s["stocks"]),
        ("Mutual Funds:", s["mf"]),
        ("ETFs/SGBs/REITs/INVITs:", s["etf_sgb"]),
        ("NPS/EPF/PPF:", s["nps_epf_ppf"]),
        ("Other (LIC + FDs):", s["other"]),
    ]
    tot = s["total"]

    line = "-" * 97
    out = [
        line,
        f"{'Type':<24} {'Invested':<14} {'Current':<14} {'PnL':<14} {'PnL%':<7} {'Today PnL':<12} {'Today%'}",
        line,
    ]
    for label, b in rows:
        out.append(
            f"{label:<24} {fmt_inr(b['invested']):<14} {fmt_inr(b['current']):<14} "
            f"{fmt_inr(b['pnl']):<14} {b['pnl_pct']:.2f}%  {fmt_inr(b['today_pnl']):<12} {b['today_pnl_pct']:.2f}%"
        )
    out.extend([
        line,
        f"{'Total:':<24} {fmt_inr(tot['invested']):<14} {fmt_inr(tot['current']):<14} "
        f"{fmt_inr(tot['pnl']):<14} {tot['pnl_pct']:.2f}%  {fmt_inr(tot['today_pnl']):<12} {tot['today_pnl_pct']:.2f}%",
        line,
    ])

    ist = timezone(timedelta(hours=5, minutes=30))
    now = datetime.now(ist)
    if now.weekday() == 4 or is_last_weekday_of_month(now):
        aline = "-" * 80
        out.extend([
            "",
            aline,
            f"{'Asset Allocation':<24} {'Invested':<14} {'Inv%':<8} {'Current':<14} {'Cur%'}",
            aline,
        ])
        for label, b in rows:
            inv_p = (b["invested"] / tot["invested"] * 100) if tot["invested"] else 0
            cur_p = (b["current"] / tot["current"] * 100) if tot["current"] else 0
            out.append(
                f"{label:<24} {fmt_inr(b['invested']):<14} {inv_p:.2f}%   "
                f"{fmt_inr(b['current']):<14} {cur_p:.2f}%"
            )
        out.append(aline)

    out.append(f"Updated at: {data['updated_at']}")
    return "<pre>" + "\n".join(out) + "</pre>"

def main():
    with open("daily_prices.json", "r", encoding="utf-8") as f:
        data = json.load(f)

    msg = build_report(data)
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    res = requests.post(url, json={"chat_id": CHAT_ID, "text": msg, "parse_mode": "HTML"}, timeout=15)
    res.raise_for_status()
    print("Telegram message sent successfully.")

if __name__ == "__main__":
    main()
