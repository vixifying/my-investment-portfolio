import json
import requests
import yfinance as yf
from datetime import datetime, timezone, timedelta

# Verified Direct Plan - Growth AMFI scheme codes
MF_SCHEME_CODES = {
    "PARAG PARIKH FLEXI CAP FUND - DIRECT PLAN": "122639",
    "UTI NIFTY 50 INDEX FUND - DIRECT PLAN": "120716",
    "NIPPON INDIA SMALL CAP FUND - DIRECT PLAN": "118778",
    "MOTILAL OSWAL MIDCAP FUND - DIRECT PLAN": "127042",
    "SBI ELSS TAX SAVER FUND - DIRECT PLAN": "119723",
    "SBI CONTRA FUND - DIRECT PLAN": "119835",
    "BANK OF INDIA ELSS TAX SAVER FUND - DIRECT PLAN": "119351",
    "CANARA ROBECO ELSS - TAX SAVER FUND - DIRECT PLAN": "118285",
    "QUANT ELSS TAX SAVER FUND - DIRECT PLAN": "120847",
    "KOTAK ELSS TAX SAVER FUND - DIRECT PLAN": "119775",
    "AXIS ELSS TAX SAVER FUND - DIRECT PLAN": "120503",
    "MIRAE ASSET ELSS TAX SAVER FUND - DIRECT PLAN": "135781",
}

TICKER_OVERRIDES = {
    "EMBASSY": "EMBASSY-RR.NS",
    "JPL": "JPL.NS",
    "MFL091126D": None,   # Handled via BSE API below
    "SGBAUG28V": None,    # Handled via NSE SGB API below
    "SGBJAN29IX": None,   # Handled via NSE SGB API below
}

BSE_DEBT_CODES = {
    "MFL091126D": "936914",
}

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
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

    if not tickers:
        return quotes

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


def fetch_nse_sgb_quotes(sgb_symbols, goldbees_quote=None):
    """Fetch live SGB prices from NSE; fallback to 1g 24K gold proxy via GOLDBEES if NSE blocks."""
    quotes = {}
    try:
        session = requests.Session()
        session.headers.update({**HEADERS, "Referer": "https://www.nseindia.com/market-data/sovereign-gold-bond"})
        session.get("https://www.nseindia.com", timeout=10)
        res = session.get("https://www.nseindia.com/api/sovereign-gold-bonds", timeout=15)
        if res.status_code == 200:
            for row in res.json().get("data", []):
                sym = row.get("symbol")
                if sym in sgb_symbols:
                    ltp = float(row.get("ltp") or row.get("lastPrice") or 0)
                    prev = float(row.get("previousClose") or row.get("prevClose") or ltp)
                    if ltp > 0:
                        quotes[sym] = {"ltp": ltp, "prev_close": prev, "source": "nse"}
    except Exception:
        pass

    # Fallback: approximate 1g gold price using GOLDBEES (~0.01g gold/unit -> ~118x scaling for 24K + SGB premium)
    if goldbees_quote:
        for sym in sgb_symbols:
            if sym not in quotes:
                quotes[sym] = {
                    "ltp": round(goldbees_quote["ltp"] * 118.0, 2),
                    "prev_close": round(goldbees_quote["prev_close"] * 118.0, 2),
                    "source": "goldbees_proxy",
                }
    return quotes


def fetch_bse_debt_quotes(debt_map):
    """Fetch live BSE NCD/bond quotes using BSE scrip codes."""
    quotes = {}
    bse_headers = {**HEADERS, "Referer": "https://www.bseindia.com/"}
    for sym, scrip_code in debt_map.items():
        try:
            url = f"https://api.bseindia.com/BseIndiaAPI/api/getScripHeaderData/w?Debtflag=D&scripcode={scrip_code}&seriesid="
            res = requests.get(url, headers=bse_headers, timeout=15).json()
            curr = res.get("CurrRate", {})
            ltp = float(curr.get("LTP") or 0)
            prev = float(res.get("Header", {}).get("PrevClose") or ltp)
            if ltp > 0:
                quotes[sym] = {"ltp": ltp, "prev_close": prev, "source": "bse"}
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

    sgb_symbols = [e["Symbol"] for e in portfolio["ETF-SGB"] if e.get("Cat") == "SGB"]
    etf_quotes.update(fetch_nse_sgb_quotes(sgb_symbols, etf_quotes.get("GOLDBEES")))
    etf_quotes.update(fetch_bse_debt_quotes(BSE_DEBT_CODES))

    mf_navs = fetch_mf_navs(portfolio["MF"])

    stocks_sum = calc_bucket(portfolio["STOCK"], stock_quotes)
    etf_sum = calc_bucket(portfolio["ETF-SGB"], etf_quotes, invested_key="Invested")
    mf_sum = calc_bucket(portfolio["MF"], mf_navs, invested_key="Invested")

    # Roll up OTHERS (NPS/EPF/PPF and LIC + FDs)
    sav = portfolio.get("OTHERS", {}).get("Savings_and_Insurance", [])
    fds = portfolio.get("OTHERS", {}).get("FD", [])

    nep_items = [x for x in sav if x["Type"] in ("EPF", "PPF", "NPS")]
    nep_inv = sum(float(x["Invested"]) for x in nep_items)
    nep_cur = sum(float(x["Current"]) for x in nep_items)
    nep_pnl = nep_cur - nep_inv

    lic_items = [x for x in sav if x["Type"] == "LIC"]
    other_inv = sum(float(x["Invested"]) for x in lic_items) + sum(float(x["Inv amt"]) for x in fds)
    other_cur = sum(float(x["Current"]) for x in lic_items) + sum(float(x["Mat Amt"]) for x in fds)
    other_pnl = other_cur - other_inv

    nep_sum = {
        "invested": round(nep_inv, 2),
        "current": round(nep_cur, 2),
        "pnl": round(nep_pnl, 2),
        "pnl_pct": round((nep_pnl / nep_inv * 100) if nep_inv else 0, 2),
        "today_pnl": 0.0,
        "today_pnl_pct": 0.0,
    }
    other_sum = {
        "invested": round(other_inv, 2),
        "current": round(other_cur, 2),
        "pnl": round(other_pnl, 2),
        "pnl_pct": round((other_pnl / other_inv * 100) if other_inv else 0, 2),
        "today_pnl": 0.0,
        "today_pnl_pct": 0.0,
    }

    all_buckets = [stocks_sum, mf_sum, etf_sum, nep_sum, other_sum]
    tot_inv = sum(b["invested"] for b in all_buckets)
    tot_cur = sum(b["current"] for b in all_buckets)
    tot_pnl = tot_cur - tot_inv
    tot_today_pnl = sum(b["today_pnl"] for b in all_buckets)
    tot_prev = tot_cur - tot_today_pnl

    ist = timezone(timedelta(hours=5, minutes=30))
    output = {
        "updated_at": datetime.now(ist).strftime("%Y-%m-%d %H:%M IST"),
        "summary": {
            "stocks": stocks_sum,
            "mf": mf_sum,
            "etf_sgb": etf_sum,
            "nps_epf_ppf": nep_sum,
            "other": other_sum,
            "total": {
                "invested": round(tot_inv, 2),
                "current": round(tot_cur, 2),
                "pnl": round(tot_pnl, 2),
                "pnl_pct": round((tot_pnl / tot_inv * 100) if tot_inv else 0, 2),
                "today_pnl": round(tot_today_pnl, 2),
                "today_pnl_pct": round((tot_today_pnl / tot_prev * 100) if tot_prev else 0, 2),
            },
        },
        "quotes": {"stocks": stock_quotes, "etf_sgb": etf_quotes, "mf": mf_navs},
    }

    with open("daily_prices.json", "w", encoding="utf-8") as f:
        json.dump(output, f, indent=2)


if __name__ == "__main__":
    main()
