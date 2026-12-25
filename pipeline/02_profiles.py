"""
02_profiles.py: size filter + company profiles.

Step 1. Size: the SEC "frames" API returns one value for EVERY company in a single request.
        We pull calendar-2025 revenue (two common XBRL revenue tags) and keep the larger one.
        Table: revenue_2025 (cik, name, revenue_2025, period_end)

Step 2. Profiles: for every Nasdaq/NYSE company with revenue >= $1B, download its
        "submissions" file, which holds the SEC industry code (SIC), fiscal year end, and
        recent filings.
        Tables: company_profiles (one row per company)
                filings          (one row per filing, recent ~1,000 per company)

Why revenue and not market value? The SEC's public-float field (dei:EntityPublicFloat)
had obvious scaling errors (e.g. one mid-cap reporting a $6.8 TRILLION float), so we use revenue.

Run with:  uv run python pipeline/02_profiles.py
"""

import duckdb
import pandas as pd

from sec_client import DB_PATH, get_json

MIN_REVENUE = 1_000_000_000   # $1B: wide net; the final universe cutoff is set in 03_universe.py

# ---------------------------------------------------------------- Step 1: size
FRAMES = "https://data.sec.gov/api/xbrl/frames"
revenue_tags = ["RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues"]
parts = []
for tag in revenue_tags:
    url = f"{FRAMES}/us-gaap/{tag}/USD/CY2025.json"
    data = get_json(url, save_as=f"frames/us-gaap_{tag}_USD_CY2025.json")
    parts.append(pd.DataFrame(data["data"]))
revenue = (
    pd.concat(parts)
    .sort_values("val", ascending=False)
    .drop_duplicates("cik")                      # keep the larger revenue figure per company
    .rename(columns={"entityName": "name", "val": "revenue_2025", "end": "period_end"})
    [["cik", "name", "revenue_2025", "period_end"]]
)

con = duckdb.connect(str(DB_PATH))
con.execute("CREATE OR REPLACE TABLE revenue_2025 AS SELECT * FROM revenue")
print(f"revenue_2025: {len(revenue):,} companies with calendar-2025 revenue in XBRL")

candidates = con.execute(f"""
    SELECT DISTINCT r.cik
    FROM revenue_2025 r
    JOIN companies c ON c.cik = r.cik
    WHERE c.exchange IN ('Nasdaq', 'NYSE')
      AND r.revenue_2025 >= {MIN_REVENUE}
    ORDER BY r.cik
""").fetchall()
candidates = [row[0] for row in candidates]
print(f"Candidates (Nasdaq/NYSE, revenue >= ${MIN_REVENUE/1e9:.0f}B): {len(candidates):,}")

# ---------------------------------------------------------------- Step 2: profiles
profiles, filings = [], []
for i, cik in enumerate(candidates, start=1):
    cik10 = f"{cik:010d}"                          # the SEC pads CIKs to 10 digits in URLs
    sub = get_json(f"https://data.sec.gov/submissions/CIK{cik10}.json", save_as=f"submissions/CIK{cik10}.json")
    if sub is None:
        continue
    profiles.append({
        "cik": cik,
        "name": sub.get("name"),
        "sic": sub.get("sic"),
        "sic_description": sub.get("sicDescription"),
        "fiscal_year_end": sub.get("fiscalYearEnd"),     # e.g. "1231" = December 31
        "state_of_incorporation": sub.get("stateOfIncorporation"),
        "tickers": ", ".join(sub.get("tickers") or []),
        "exchanges": ", ".join(e for e in (sub.get("exchanges") or []) if e),
        "filer_category": sub.get("category"),
    })
    recent = pd.DataFrame(sub["filings"]["recent"])
    recent["cik"] = cik
    filings.append(recent)
    if i % 100 == 0 or i == len(candidates):
        print(f"  profiles: {i:,} / {len(candidates):,}", flush=True)

profiles = pd.DataFrame(profiles)
profiles["sic"] = pd.to_numeric(profiles["sic"], errors="coerce").astype("Int64")
filings = pd.concat(filings, ignore_index=True)[
    ["cik", "accessionNumber", "form", "filingDate", "reportDate", "items", "primaryDocument", "primaryDocDescription"]
].rename(columns={
    "accessionNumber": "accession_number", "filingDate": "filing_date", "reportDate": "report_date",
    "primaryDocument": "primary_document", "primaryDocDescription": "primary_doc_description",
})
filings["filing_date"] = pd.to_datetime(filings["filing_date"], errors="coerce")
filings["report_date"] = pd.to_datetime(filings["report_date"], errors="coerce")

con.execute("CREATE OR REPLACE TABLE company_profiles AS SELECT * FROM profiles")
con.execute("CREATE OR REPLACE TABLE filings AS SELECT * FROM filings")
print(f"company_profiles: {len(profiles):,} rows | filings: {len(filings):,} rows")
con.close()
