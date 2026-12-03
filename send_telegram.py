import json
import os
import requests
from datetime import datetime, timezone, timedelta
from PIL import Image, ImageDraw, ImageFont

BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]

FONT_PATHS = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    "C:/Windows/Fonts/consolab.ttf",
]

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

def build_report_lines(data):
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
        "   VRIDHI PORTFOLIO REPORT",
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
    return out

def load_font(size=22):
    for path in FONT_PATHS:
        if os.path.exists(path):
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()

def render_report_image(lines, out_path="vridhi_report.png"):
    font = load_font(size=22)
    pad_x, pad_y = 24, 24
    line_height = 30

    # Measure max width
    dummy_img = Image.new("RGB", (1, 1))
    dummy_draw = ImageDraw.Draw(dummy_img)
    max_w = max(dummy_draw.textlength(line, font=font) for line in lines)

    img_w = int(max_w) + pad_x * 2
    img_h = len(lines) * line_height + pad_y * 2

    img = Image.new("RGB", (img_w, img_h), color=(20, 20, 20))
    draw = ImageDraw.Draw(img)

    # Draw a crisp 3-bar chart icon next to the title
    icon_x, icon_y = pad_x + 2, pad_y + 4
    draw.rectangle([icon_x, icon_y + 10, icon_x + 5, icon_y + 20], fill=(76, 175, 80))   # Green
    draw.rectangle([icon_x + 8, icon_y + 2, icon_x + 13, icon_y + 20], fill=(239, 83, 80))  # Red
    draw.rectangle([icon_x + 16, icon_y + 6, icon_x + 21, icon_y + 20], fill=(66, 165, 245)) # Blue

    y = pad_y
    for line in lines:
        draw.text((pad_x, y), line, font=font, fill=(238, 238, 238))
        y += line_height

    img.save(out_path)
    return out_path

def main():
    with open("daily_prices.json", "r", encoding="utf-8") as f:
        data = json.load(f)

    lines = build_report_lines(data)
    img_path = render_report_image(lines)

    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendPhoto"
    with open(img_path, "rb") as photo:
        res = requests.post(
            url,
            data={"chat_id": CHAT_ID},
            files={"photo": photo},
            timeout=20,
        )
    res.raise_for_status()
    print("Telegram report image sent successfully.")

if __name__ == "__main__":
    main()
