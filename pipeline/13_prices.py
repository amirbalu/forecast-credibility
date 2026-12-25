"""Download daily stock prices from Tiingo's official free API.

Needs a free key from tiingo.com, saved in .env as  TIINGO_API_KEY=...
The free plan allows 50 requests an hour and we need about 70 (one per ticker), so:
run it, wait an hour, run it again. It skips whatever is already saved.

Tiingo's free data is for personal use only: prices stay in data/ (never uploaded to
GitHub), and we publish our results, not their prices.

Run:  uv run python pipeline/13_prices.py
"""
import gzip
import json
import os
import time

import duckdb
import pandas as pd
import requests

from sec_client import DB_PATH, RAW_DIR      # importing this also loads .env

KEY = os.getenv("TIINGO_API_KEY", "").strip()
FOLDER = RAW_DIR / "prices"
FUNDS = ["SPY", "XLK", "SMH", "XLI"]         # market and sector comparisons


def download(ticker: str) -> str:
    """Save one ticker's prices. Returns 'ok', 'limit' or an error message."""
    r = requests.get(
        f"https://api.tiingo.com/tiingo/daily/{ticker}/prices",
        params={"startDate": "2015-01-01"},
        headers={"Authorization": f"Token {KEY}"},   # in the header, so the key never appears in a URL
        timeout=60,
    )
    if r.status_code == 429:
        return "limit"
    if r.status_code in (401, 403):
        raise SystemExit("Tiingo didn't accept the key. Check TIINGO_API_KEY in .env.")
    if r.status_code != 200:
        return f"error {r.status_code}"
    data = r.json()
    if not isinstance(data, list) or not data:
        return "limit" if "limit" in str(data).lower() else "no data"
    with gzip.open(FOLDER / f"{ticker}.json.gz", "wt") as f:
        json.dump(data, f)
    return "ok"


def main() -> None:
    FOLDER.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(DB_PATH))
    tickers = FUNDS + [t for (t,) in con.execute("select ticker from metrics.score_frozen_2020 order by 1").fetchall()]
    todo = [t for t in tickers if not (FOLDER / f"{t}.json.gz").exists()]

    if todo and not KEY:
        raise SystemExit(f"{len(todo)} tickers to download, but there's no TIINGO_API_KEY in .env yet.")
    problems = {}
    for t in todo:
        result = download(t)
        if result == "limit":
            print("Reached the hourly limit. Wait an hour, then run this again.")
            break
        if result != "ok":
            problems[t] = result
        time.sleep(0.5)

    saved = [t for t in tickers if (FOLDER / f"{t}.json.gz").exists()]
    print(f"Saved: {len(saved)} of {len(tickers)} tickers. Problems: {problems or 'none'}")
    if not saved:
        return
    frames = []
    for t in saved:
        with gzip.open(FOLDER / f"{t}.json.gz", "rt") as f:
            df = pd.DataFrame(json.load(f))
        frames.append(df.assign(ticker=t, date=pd.to_datetime(df["date"]).dt.date)[["ticker", "date", "close", "adjClose", "volume"]])
    # Named new_prices on purpose: if it were called "prices", DuckDB would read the
    # OLD prices table instead of this fresh data, and new tickers would never appear.
    new_prices = pd.concat(frames).rename(columns={"adjClose": "adj_close"})
    con.execute("create or replace table prices as select ticker, date::date as date, close, adj_close, volume from new_prices")
    print(con.sql("select count(distinct ticker) as tickers, count(*) as days, min(date) as first_day, max(date) as last_day from prices").df().to_string(index=False))


if __name__ == "__main__":
    main()
