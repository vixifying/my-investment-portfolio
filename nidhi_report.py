import html
import json
import os
from datetime import datetime
from zoneinfo import ZoneInfo

import requests
from google import genai
from google.genai import types

HOLDINGS_FILE = "final_holdings.json"
MODEL_ID = os.environ.get("GEMINI_MODEL", "gemini-4-hydrogen")
GEMINI_API_KEY = os.environ["GEMINI_API_KEY"]
TELEGRAM_BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
TELEGRAM_CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]


def load_holdings(path: str) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def build_prompt(holdings: dict, now_ist: datetime) -> str:
    today_str = now_ist.strftime("%A, %d %b %Y")
    short_date = now_ist.strftime("%d %b %Y")

    stocks = [
        f"{item['Symbol']} ({item['Qty']} Qty)"
        for item in holdings.get("STOCK", [])
    ]
    etf_sgb = [
        f"{item['Symbol']} ({item['Qty']} Qty)"
        for item in holdings.get("ETF-SGB", [])
    ]
    sips = json.dumps(holdings.get("SIP", []), indent=2)
    fds = json.dumps(holdings.get("OTHERS", {}).get("FD", []), indent=2)

    return f"""Today's date is {today_str} (IST).

First, check via Google Search if today ({short_date}) is an NSE India equity market holiday.
- If today IS an NSE market holiday, respond ONLY with the exact string: NSE_HOLIDAY
- Otherwise, generate the Nidhi morning portfolio and market report using the portfolio data below and live Google Search results.

Portfolio Context:
- Note: JPL is Jio Platforms Limited, and MFL091126D is Muthoot Fincorp Ltd NCD.
- Stocks: {", ".join(stocks)}
- ETFs / REITs / InvITs / SGBs / Debt: {", ".join(etf_sgb)}
- SIP Schedule:
{sips}
- Fixed Deposits (OTHERS.FD):
{fds}

Instructions:
1. Check today's date ({today_str}) against the SIP Schedule (Monthly dates: 10th, 16th, 20th; Weekly: Mondays). Calculate the total rupee amount due today (for Qty-based SIPs, list the quantity). If none are due today, state "None today" and show the next upcoming SIP date.
2. Check OTHERS.FD and flag any FD maturing within the next 15 days from {short_date} (show FD Name, Maturity Date, Principal, and Interest Rate). If none, state "None".
3. Search for today's corporate actions (Dividend ex-date, Bonus ex-date, Rights, AGM/EGM) for all stocks, ETFs, REITs, and InvITs in the portfolio.
4. Search for key pre-market news from the past day: GIFT Nifty level & expected Nifty/Sensex opening cue, major news affecting my specific holdings, and broader Indian market/macro headlines.
5. Output ONLY the plain fixed-width report below (no markdown code fences, no intro/outro text). Strictly wrap ALL lines to a maximum of 63 characters, using a 2-space indent on wrapped continuation lines:

------------------------------------------
Today's Dividend ({short_date}):
------------------------------------------
<SYMBOL>(<Qty>Qty) - ₹<Div>/share - Total: ₹<Total>
(or "None" if no dividend ex-dates today)
------------------------------------------
Total Dividend Today: ₹...
------------------------------------------
Todays Events ({today_str}):
---------------------------------------------------------------
SIP DUE: <Fund/Asset>(₹<Amt> or <Qty>Qty), ...
Total Amount Due: ₹...
---------------------------------------------------------------
Dividend ex-date: <Symbols or None>
Bonus Ex Date: <Symbols or None>
Rights: <Symbols or None>
AGM/EGM: <Symbols or None>
FD Maturity Alert (Next 15 Days): <FD details or None>
---------------------------------------------------------------
Todays News (Portfolio):
- <Bullet 1 wrapped to <=63 chars>
- <Bullet 2 wrapped to <=63 chars>
---------------------------------------------------------------
Todays News (Market):
- <GIFT Nifty level & expected Nifty/Sensex cue, <=63 chars>
- <Key Indian market / macro headlines, <=63 chars>
"""


def generate_report(prompt: str) -> str:
    client = genai.Client(api_key=GEMINI_API_KEY)
    config = types.GenerateContentConfig(
        tools=[types.Tool(google_search=types.GoogleSearch())],
        temperature=0.2,
    )
    response = client.models.generate_content(
        model=MODEL_ID,
        contents=prompt,
        config=config,
    )
    return (response.text or "").strip()


def send_telegram_message(text: str) -> None:
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    max_len = 3900  # Leave headroom for <pre> tags within Telegram's 4096-char limit
    chunks = [text[i : i + max_len] for i in range(0, len(text), max_len)]

    for chunk in chunks:
        payload = {
            "chat_id": TELEGRAM_CHAT_ID,
            "text": f"<pre>{html.escape(chunk)}</pre>",
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        }
        resp = requests.post(url, json=payload, timeout=30)
        resp.raise_for_status()


def main() -> None:
    now_ist = datetime.now(ZoneInfo("Asia/Kolkata"))
    holdings = load_holdings(HOLDINGS_FILE)
    prompt = build_prompt(holdings, now_ist)

    report = generate_report(prompt)
    if not report or report.strip() == "NSE_HOLIDAY":
        print("NSE market holiday detected. Skipping Telegram notification.")
        return

    # Strip accidental markdown fences if the model adds them
    if report.startswith("```"):
        lines = report.splitlines()
        report = "\n".join(lines[1:-1] if lines[-1].strip() == "```" else lines[1:])

    send_telegram_message(report)
    print("Nidhi report sent to Telegram successfully.")


if __name__ == "__main__":
    main()
