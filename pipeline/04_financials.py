"""
04_financials.py: reported financials + full filing history for the universe.

For each company in the `universe` table (built by 03_universe.py):

  A. companyfacts (XBRL): every number the company has tagged in its 10-Q/10-K filings.
     We keep only the tags we need (revenue, EPS, net income) and store them in a long table:
        xbrl_facts (cik, tag, unit, period_start, period_end, value, fiscal_year, fiscal_period,
                    form, filed, frame, accession_number)
     One row = one reported number for one period in one filing. The same quarter can appear
     several times (e.g. reported in the 10-Q, then repeated as the prior-year comparison
     in next year's 10-Q). We clean that up later in SQL/dbt, not here: raw stays raw.

  B. Older filings: the submissions file only lists the most recent ~1,000 filings. Big
     companies file many forms (insider-trading Form 4s especially), so their 2015-era 8-Ks
     live in extra "page" files. We download those so the `filings` table reaches back to 2015.

Run with:  uv run python pipeline/04_financials.py
"""

import duckdb
import pandas as pd

from sec_client import DB_PATH, get_json

TAGS = {
    # Revenue: companies use different tags, and some switched tags in 2018 (new revenue standard, ASC 606)
    "Revenues": "USD",
    "RevenueFromContractWithCustomerExcludingAssessedTax": "USD",
    "RevenueFromContractWithCustomerIncludingAssessedTax": "USD",
    "SalesRevenueNet": "USD",
    "SalesRevenueGoodsNet": "USD",
    # Earnings per share (GAAP). Note: most guidance is NON-GAAP EPS, which is not in XBRL.
    "EarningsPerShareDiluted": "USD/shares",
    "EarningsPerShareBasic": "USD/shares",
    "NetIncomeLoss": "USD",
}
START_YEAR = 2014   # one year before the 2015 scoring window, for prior-year comparisons

con = duckdb.connect(str(DB_PATH))
universe = [r[0] for r in con.execute("SELECT cik FROM universe ORDER BY cik").fetchall()]
print(f"Universe: {len(universe)} companies")

# ---------------------------------------------------------------- A. XBRL facts
fact_rows = []
for i, cik in enumerate(universe, start=1):
    cik10 = f"{cik:010d}"
    facts = get_json(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik10}.json",
                     save_as=f"companyfacts/CIK{cik10}.json.gz")
    if facts is None:
        print(f"  no companyfacts for CIK {cik}")
        continue
    gaap = facts.get("facts", {}).get("us-gaap", {})
    for tag, unit in TAGS.items():
        for f in gaap.get(tag, {}).get("units", {}).get(unit, []):
            fact_rows.append({
                "cik": cik, "tag": tag, "unit": unit,
                "period_start": f.get("start"), "period_end": f.get("end"), "value": f.get("val"),
                "fiscal_year": f.get("fy"), "fiscal_period": f.get("fp"), "form": f.get("form"),
                "filed": f.get("filed"), "frame": f.get("frame"), "accession_number": f.get("accn"),
            })
    if i % 25 == 0 or i == len(universe):
        print(f"  companyfacts: {i} / {len(universe)}", flush=True)

facts_df = pd.DataFrame(fact_rows)
for col in ["period_start", "period_end", "filed"]:
    facts_df[col] = pd.to_datetime(facts_df[col], errors="coerce")
facts_df = facts_df[facts_df["period_end"].dt.year >= START_YEAR]
con.execute("CREATE OR REPLACE TABLE xbrl_facts AS SELECT * FROM facts_df")
print(f"xbrl_facts: {len(facts_df):,} rows")

# ---------------------------------------------------------------- B. older filings
extra = []
for i, cik in enumerate(universe, start=1):
    cik10 = f"{cik:010d}"
    sub = get_json(f"https://data.sec.gov/submissions/CIK{cik10}.json", save_as=f"submissions/CIK{cik10}.json")
    for page in sub["filings"].get("files", []):
        if page.get("filingTo", "9999") < f"{START_YEAR}-01-01":
            continue                                   # this page is entirely older than we need
        older = get_json(f"https://data.sec.gov/submissions/{page['name']}", save_as=f"submissions/{page['name']}.gz")
        df = pd.DataFrame(older)
        df["cik"] = cik
        extra.append(df)
    if i % 50 == 0 or i == len(universe):
        print(f"  older filing pages: {i} / {len(universe)}", flush=True)

if extra:
    older = pd.concat(extra, ignore_index=True)[
        ["cik", "accessionNumber", "form", "filingDate", "reportDate", "items", "primaryDocument", "primaryDocDescription"]
    ].rename(columns={
        "accessionNumber": "accession_number", "filingDate": "filing_date", "reportDate": "report_date",
        "primaryDocument": "primary_document", "primaryDocDescription": "primary_doc_description",
    })
    older["filing_date"] = pd.to_datetime(older["filing_date"], errors="coerce")
    older["report_date"] = pd.to_datetime(older["report_date"], errors="coerce")
    con.execute("""
        INSERT INTO filings
        SELECT * FROM older
        WHERE NOT EXISTS (SELECT 1 FROM filings f
                          WHERE f.cik = older.cik AND f.accession_number = older.accession_number)
        -- match on company AND filing number: one joint filing can be listed under two companies
    """)
total = con.execute("SELECT COUNT(*) FROM filings").fetchall()[0][0]
print(f"filings: {total:,} rows after adding older pages")
con.close()
