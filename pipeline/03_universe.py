"""
03_universe.py: pick the starting universe of companies.

Rule (all must be true):
  1. Listed on Nasdaq or NYSE                          (from the SEC ticker list)
  2. Calendar-2025 revenue >= MIN_REVENUE              (from XBRL frames)
  3. SEC industry code (SIC) is in a tech, semiconductor, or industrial range below
  4. Files US domestic reports (10-K/10-Q), so guidance and actuals use the same calendar

Why these industries? Tech, semiconductor, and industrial companies commonly give
quarterly revenue guidance in their earnings releases, which is what we need to measure.
Whether each company ACTUALLY guides is confirmed in Week 2 when we read the releases;
some will drop out then.

Creates table: universe (cik, name, ticker, sector_group, sic, sic_description, revenue_2025, fiscal_year_end)

Run with:  uv run python pipeline/03_universe.py
"""

import duckdb

from sec_client import DB_PATH

MIN_REVENUE = 2_000_000_000   # chosen so the universe lands at ~150-300 companies

# SIC code ranges -> our sector label. Source: https://www.sec.gov/search-filings/standard-industrial-classification-sic-code-list
SECTOR_RANGES = [
    # (low, high, label)
    (3674, 3674, "Semiconductors"),
    (3559, 3559, "Semiconductors"),              # special industry machinery: at $2B+ this is semiconductor equipment (Lam Research)
    (3570, 3579, "Tech hardware"),            # computers, storage, networking
    (3660, 3669, "Tech hardware"),            # communications equipment
    (3670, 3673, "Tech hardware"),            # electronic components (excl. semis)
    (3675, 3679, "Tech hardware"),
    (3825, 3825, "Tech hardware"),            # electronic test & measurement (e.g. Teradyne)
    (3827, 3827, "Tech hardware"),            # optical instruments (e.g. KLA)
    # 3826 (laboratory analytical instruments) deliberately EXCLUDED: life-science tools, not tech
    (7370, 7379, "Software & IT services"),
    (3490, 3499, "Industrials"),              # misc fabricated metal (e.g. Parker-Hannifin)
    (3510, 3558, "Industrials"),              # engines, farm, construction, industrial machinery
    (3560, 3569, "Industrials"),              # general industrial machinery
    (3580, 3599, "Industrials"),              # HVAC, misc machinery
    (3600, 3659, "Industrials"),              # electrical equipment
    (3690, 3699, "Industrials"),
    (3720, 3729, "Industrials"),              # aircraft & parts
    (3740, 3743, "Industrials"),              # railroad equipment
    (3760, 3769, "Industrials"),              # missiles & space
    (3812, 3812, "Industrials"),              # defense electronics / navigation
    (3820, 3824, "Industrials"),              # process-control instruments
    (3829, 3829, "Industrials"),
]

case_sql = "CASE\n" + "\n".join(
    f"        WHEN p.sic BETWEEN {lo} AND {hi} THEN '{label}'" for lo, hi, label in SECTOR_RANGES
) + "\n    END"

con = duckdb.connect(str(DB_PATH))
con.execute(f"""
CREATE OR REPLACE TABLE universe AS
WITH labeled AS (
    SELECT
        p.cik,
        p.name,
        SPLIT_PART(p.tickers, ', ', 1)  AS ticker,      -- first listed ticker (usually the common stock)
        {case_sql}                      AS sector_group,
        p.sic,
        p.sic_description,
        r.revenue_2025,
        p.fiscal_year_end
    FROM company_profiles p
    JOIN revenue_2025 r ON r.cik = p.cik
    WHERE r.revenue_2025 >= {MIN_REVENUE}
      AND EXISTS (SELECT 1 FROM filings f WHERE f.cik = p.cik AND f.form = '10-Q')   -- US domestic filer
)
SELECT * FROM labeled
WHERE sector_group IS NOT NULL
ORDER BY revenue_2025 DESC
""")

print(con.execute("""
    SELECT sector_group, COUNT(*) AS companies, ROUND(MEDIAN(revenue_2025)/1e9, 1) AS median_rev_bn
    FROM universe GROUP BY sector_group ORDER BY companies DESC
""").df().to_string(index=False))
print(f"\nUniverse size: {con.execute('SELECT COUNT(*) FROM universe').fetchall()[0][0]} companies")
con.close()
