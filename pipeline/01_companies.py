"""
01_companies.py: download the SEC's list of companies with tickers and load it into DuckDB.

Source: https://www.sec.gov/files/company_tickers_exchange.json
Creates table: companies (cik, name, ticker, exchange)

Run with:  uv run python pipeline/01_companies.py
"""

import duckdb
import pandas as pd

from sec_client import DB_PATH, get_json

raw = get_json(
    "https://www.sec.gov/files/company_tickers_exchange.json",
    save_as="company_tickers_exchange.json",
)

# The file looks like {"fields": ["cik","name","ticker","exchange"], "data": [[320193, "Apple Inc.", "AAPL", "Nasdaq"], ...]}
companies = pd.DataFrame(raw["data"], columns=raw["fields"])
print(f"Downloaded {len(companies):,} ticker rows from the SEC.")

con = duckdb.connect(str(DB_PATH))
con.execute("CREATE OR REPLACE TABLE companies AS SELECT * FROM companies")
n = con.execute("SELECT COUNT(*) FROM companies").fetchall()[0][0]
print(f"Loaded {n:,} rows into the 'companies' table in {DB_PATH.name}.")
con.close()
