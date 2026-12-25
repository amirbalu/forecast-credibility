"""
06_label_sample.py: pick the main press release in each earnings 8-K, then draw the
hand-labeling sample.

A. Main press release per filing. Companies label the same exhibit differently
   (EX-99.1, EX-99.01, EX-99), so we pick by priority:
       EX-99.1  >  EX-99.01  >  EX-99  >  lowest-numbered other EX-99.x
   Table: release_primary (cik, accession_number, filing_date, doc_type, filename, url)

B. Hand-labeling sample (~100 releases). A random sample could be all 2025 software
   companies by chance, so we STRATIFY: 4 sectors x 4 time periods, 6 releases each (96),
   preferring one release per company (two only where a cell runs short), using a fixed random seed so anyone re-running this
   gets the identical sample. Plus the NVIDIA release already labeled = 97+ rows.
   Output: labels/hand_labels.csv (keeps any rows already labeled)

Run with:  uv run python pipeline/06_label_sample.py
"""

from pathlib import Path

import duckdb
import pandas as pd

from sec_client import DB_PATH, PROJECT_DIR

SEED = 42
PER_CELL = 6
LABELS = PROJECT_DIR / "labels" / "hand_labels.csv"

con = duckdb.connect(str(DB_PATH))

# ---------------------------------------------------------------- A. main press release
con.execute("""
CREATE OR REPLACE TABLE release_primary AS
SELECT cik, accession_number, filing_date, doc_type, filename, url
FROM (
    SELECT *,
           ROW_NUMBER() OVER (
               PARTITION BY accession_number
               ORDER BY CASE doc_type WHEN 'EX-99.1' THEN 1 WHEN 'EX-99.01' THEN 2 WHEN 'EX-99' THEN 3 ELSE 4 END,
                        doc_type, filename
           ) AS priority
    FROM release_docs
)
WHERE priority = 1
""")
print(con.execute("SELECT doc_type, COUNT(*) AS filings FROM release_primary GROUP BY 1 ORDER BY 2 DESC LIMIT 6").df().to_string(index=False))

# ---------------------------------------------------------------- B. stratified sample
pool = con.execute(f"""
    SELECT r.accession_number, u.ticker, u.sector_group, r.filing_date, r.url AS release_url,
           'https://www.sec.gov/Archives/edgar/data/' || r.cik || '/' || REPLACE(r.accession_number, '-', '')
               || '/' || r.accession_number || '-index.htm' AS filing_index_url,
           CASE WHEN YEAR(r.filing_date) <= 2017 THEN '2015-2017'
                WHEN YEAR(r.filing_date) <= 2020 THEN '2018-2020'
                WHEN YEAR(r.filing_date) <= 2023 THEN '2021-2023'
                ELSE '2024-2026' END AS period,
           HASH(r.accession_number || '{SEED}') AS r      -- deterministic "random" order: same seed, same sample
    FROM release_primary r
    JOIN universe u ON u.cik = r.cik
    WHERE u.ticker <> 'NVDA'                              -- NVIDIA is already labeled
    ORDER BY r
""").df()

# Fill each sector x period cell: first with companies not yet used, then (only if the cell
# is still short, e.g. semiconductors 2015-2017) allow a company's second release.
used, picks = {}, []
for max_per_company in (1, 2):
    for (sector, period), cell in pool.groupby(["sector_group", "period"], sort=True):
        have = sum(1 for p in picks if p["sector_group"] == sector and p["period"] == period)
        for row in cell.itertuples(index=False):
            if have >= PER_CELL:
                break
            if used.get(row.ticker, 0) < max_per_company and row.accession_number not in {p["accession_number"] for p in picks}:
                picks.append(row._asdict())
                used[row.ticker] = used.get(row.ticker, 0) + 1
                have += 1
sample = pd.DataFrame(picks).sort_values("filing_date")
con.close()

label_cols = ["guided_period_label", "revenue_guided", "rev_low", "rev_high", "rev_mid", "rev_unit",
              "rev_given_as", "eps_guided", "eps_basis", "eps_low", "eps_high", "eps_mid", "notes"]
id_cols = ["accession_number", "ticker", "sector_group", "filing_date", "release_url", "filing_index_url"]

existing = pd.read_csv(LABELS, dtype=str) if LABELS.exists() else pd.DataFrame(columns=id_cols + label_cols)
for col in id_cols + label_cols:
    if col not in existing.columns:
        existing[col] = ""
new = sample[~sample["accession_number"].isin(existing["accession_number"])].copy()
new["filing_date"] = pd.to_datetime(new["filing_date"]).dt.date.astype(str)
for col in label_cols:
    new[col] = ""
out = pd.concat([existing[id_cols + label_cols], new[id_cols + label_cols]], ignore_index=True)
out.to_csv(LABELS, index=False)

print(f"\nSample drawn: {len(sample)} releases (+ {len(existing)} already in the file) -> {len(out)} rows in {LABELS.name}")
print(sample.groupby(["sector_group", "period"]).size().unstack().to_string())
