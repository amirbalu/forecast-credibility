"""Save small, clean files for the Tableau dashboard in dashboard/.

Only SEC-based numbers and our own results go in. Stock prices stay out, because
Tableau Public is public and Tiingo's free data is for personal use.

Run:  uv run python pipeline/15_export_dashboard.py
"""
import duckdb

from sec_client import DB_PATH, PROJECT_DIR

OUT = PROJECT_DIR / "dashboard"
OUT.mkdir(exist_ok=True)
con = duckdb.connect(str(DB_PATH), read_only=True)

# One row per company per quarter, with the company's overall score alongside.
company_quarters = con.execute("""
    select
        f.ticker                                as "Ticker",
        c.name                                  as "Company",
        f.sector_group                          as "Sector",
        f.period_end                            as "Quarter End",
        round(f.guided_low  / 1e6, 1)           as "Guided Low ($M)",
        round(f.guided_mid  / 1e6, 1)           as "Guided Midpoint ($M)",
        round(f.guided_high / 1e6, 1)           as "Guided High ($M)",
        round(f.actual_revenue / 1e6, 1)        as "Actual Revenue ($M)",
        round(100 * f.guidance_error, 2)        as "Guidance Error (%)",
        case f.outcome when 'above' then 'Above range' when 'inside' then 'Inside range'
                       when 'below' then 'Below range' else 'No range given' end as "Result",
        case when f.guidance_error > 0 then 100 else 0 end as "Beat Midpoint (%)",
        round(k.sandbagging_score, 2)           as "Sandbagging Score",
        k.quarters                              as "Quarters of History"
    from metrics.fct_guidance_outcome f
    join metrics.company_credibility k using (cik)
    join metrics.stg_companies c using (cik)
    order by 1, 4
""").df()

# The backtest: one row per calendar quarter.
backtest = con.execute("""
    select calendar_quarter as "Quarter",
           round(high_minus_low_pct, 2) as "Sandbaggers Minus Low Group (pct pts)"
    from backtest_by_quarter order by 1
""").df()

for name, df in {"company_quarters": company_quarters, "backtest_by_quarter": backtest}.items():
    df.to_csv(OUT / f"{name}.csv", index=False)
    print(f"dashboard/{name}.csv: {len(df):,} rows")
