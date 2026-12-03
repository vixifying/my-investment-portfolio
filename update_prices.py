import json
import requests
import yfinance as yf
from datetime import datetime, timezone, timedelta

# Map your MF names to AMFI scheme codes (lookup via https://api.mfapi.in/mf/search?q=...)
MF_SCHEME_CODES = {
    "PARAG PARIKH FLEXI CAP FUND - DIRECT PLAN": "122639",
    "UTI NIFTY 50 INDEX FUND - DIRECT PLAN": "120716",
    "NIPPON INDIA SMALL CAP FUND - DIRECT PLAN": "118778",
    "MOTILAL OSWAL MIDCAP FUND - DIRECT PLAN": "127042",
    "SBI ELSS TAX SAVER FUND - DIRECT PLAN": "119723",
    "SBI CONTRA FUND - DIRECT PLAN": "119835",
    "BANK OF INDIA ELSS TAX SAVER FUND - DIRECT PLAN": "119383",
    "CANARA ROBECO ELSS - TAX SAVER FUND - DIRECT PLAN": "118278",
    "QUANT ELSS TAX SAVER FUND - DIRECT PLAN": "120847",
    "KOTAK ELSS TAX SAVER FUND - DIRECT PLAN": "119775",
    "AXIS ELSS TAX SAVER FUND - DIRECT PLAN": "120503",
    "MIRAE ASSET ELSS TAX SAVER FUND - DIRECT PLAN": "135781",
}

# Custom ticker overrides where NSE symbol differs on Yahoo Finance
TICKER_OVERRIDES = {
    "EMBASSY": "EMBASSY-RR.NS",
    "JPL": "JPL.NS",              # Jio Platforms Ltd (NSE: JPL / BSE: 545004)
    "MFL091126D": "MFL091126D.BO", # Muthoot Fincorp Ltd NCD (BSE; falls back to ₹1,000 if unavailable)
}


def fetch_yf_quotes(symbols):
    quotes = {}
    tickers = []
    sym_to_ticker = {}
    for sym in symbols:
        if sym in TICKER_OVERRIDES:
            if TICKER_OVERRIDES[sym]:
                t = TICKER_OVERRIDES[sym]
                tickers.append(t)
                sym_to_ticker[sym] = t
        else:
            t = f"{sym}.NS"
            tickers.append(t)
            sym_to_ticker[sym] = t

    data = yf.download(tickers, period="5d", progress=False, group_by="ticker", threads=True)
    for sym, t in sym_to_ticker.items():
        try:
            closes = data[t]["Close"].dropna() if len(tickers) > 1 else data["Close"].dropna()
            if len(closes) >= 2:
                quotes[sym] = {"ltp": float(closes.iloc[-1]), "prev_close": float(closes.iloc[-2])}
            elif len(closes) == 1:
                quotes[sym] = {"ltp": float(closes.iloc[-1]), "prev_close": float(closes.iloc[-1])}
        except Exception:
            pass
    return quotes

def fetch_mf_navs(mf_list):
    navs = {}
    for name in set(m["Symbol"] for m in mf_list):
        code = MF_SCHEME_CODES.get(name)
        if not code:
            continue
        try:
            res = requests.get(f"https://api.mfapi.in/mf/{code}", timeout=15).json()
            entries = res.get("data", [])
            if len(entries) >= 2:
                navs[name] = {
                    "ltp": float(entries[0]["nav"]),
                    "prev_close": float(entries[1]["nav"]),
                    "nav_date": entries[0]["date"],
                }
        except Exception:
            pass
    return navs

def calc_bucket(items, quotes, price_key="Price", invested_key=None):
    invested = current = today_pnl = 0.0
    for item in items:
        qty = float(item["Qty"])
        cost = float(item[invested_key]) if invested_key and invested_key in item else qty * float(item[price_key])
        q = quotes.get(item["Symbol"])
        ltp = q["ltp"] if q else float(item[price_key])
        prev = q["prev_close"] if q else ltp

        invested += cost
        current += qty * ltp
        today_pnl += qty * (ltp - prev)

    pnl = current - invested
    prev_val = current - today_pnl
    return {
        "invested": round(invested, 2),
        "current": round(current, 2),
        "pnl": round(pnl, 2),
        "pnl_pct": round((pnl / invested * 100) if invested else 0, 2),
        "today_pnl": round(today_pnl, 2),
        "today_pnl_pct": round((today_pnl / prev_val * 100) if prev_val else 0, 2),
    }

def main():
    with open("final_holdings.json", "r", encoding="utf-8") as f:
        portfolio = json.load(f)

    stock_quotes = fetch_yf_quotes([s["Symbol"] for s in portfolio["STOCK"]])
    etf_quotes = fetch_yf_quotes([e["Symbol"] for e in portfolio["ETF-SGB"]])
    mf_navs = fetch_mf_navs(portfolio["MF"])

    ist = timezone(timedelta(hours=5, minutes=30))
    output = {
        "updated_at": datetime.now(ist).strftime("%Y-%m-%d %H:%M IST"),
        "summary": {
            "stocks": calc_bucket(portfolio["STOCK"], stock_quotes),
            "etf_sgb": calc_bucket(portfolio["ETF-SGB"], etf_quotes, invested_key="Invested"),
            "mf": calc_bucket(portfolio["MF"], mf_navs, invested_key="Invested"),
        },
        "quotes": {"stocks": stock_quotes, "etf_sgb": etf_quotes, "mf": mf_navs},
    }

    with open("daily_prices.json", "w", encoding="utf-8") as f:
        json.dump(output, f, indent=2)

if __name__ == "__main__":
    main()
