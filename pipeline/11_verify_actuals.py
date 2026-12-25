"""Check the dbt actuals against a second source: the company's own press release.

The actual revenue in metrics.fct_guidance_error comes from SEC's XBRL data. This
script looks for that same number in the results press release the company filed
after the quarter ended. The dbt models never read that text, so a match is real
independent evidence. To see how often a match happens by luck, it also searches
for a deliberately wrong number (3% higher).

Run:  uv run python pipeline/11_verify_actuals.py
"""
import re
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import duckdb

from release_text import release_text

DB = Path(__file__).resolve().parent.parent / "data" / "forecast.duckdb"


def ways_to_write(v: float) -> list[str]:
    """$675,580,000 could be printed as 675,580 or 675.6 or 676 or 0.68 billion."""
    return [f"{v/1e3:,.0f}", f"{v/1e6:,.1f}", f"{v/1e6:,.0f}", f"{v/1e9:.2f} billion", f"{v/1e9:.3f} billion"]


def found(v: float, text: str) -> bool:
    return any(re.search(rf"(?<![\d.,]){re.escape(w)}(?![\d]|[.,]\d)", text) for w in ways_to_write(v))


def check(row: tuple) -> tuple[str, bool]:
    actual, urls, accs = row
    text = " ".join(release_text(u, a) for u, a in zip(urls, accs) if isinstance(u, str))
    if not text:
        return "no release", False
    return ("match" if found(actual, text) else "no match"), found(actual * 1.03, text)


def main() -> None:
    con = duckdb.connect(str(DB))
    rows = con.execute("""
        select f.accession_number, f.ticker, f.period_end, f.actual_revenue, f.actual_source, f.guidance_error,
               list(r.url) as urls, list(r.accession_number) as accs
        from metrics.fct_guidance_error f
        left join release_primary r
          on r.cik = f.cik and r.filing_date::date > f.period_end
         and r.filing_date::date <= f.period_end + 100
        group by all
    """).df()

    jobs = [(v, list(u), list(a)) for v, u, a in zip(rows.actual_revenue, rows.urls, rows.accs)]
    with ProcessPoolExecutor(max_workers=4) as pool:      # 4 searches at a time
        results = list(pool.map(check, jobs, chunksize=50))
    rows["status"] = [s for s, _ in results]
    rows["luck"] = [l for _, l in results]
    rows = rows.drop(columns=["urls", "accs"])
    con.execute("create or replace table actuals_check as select * from rows")

    checked = rows[rows.status != "no release"]
    print(rows.status.value_counts().to_string())
    print(f"\nMatched: {(checked.status == 'match').mean():.1%} of {len(checked)} checked")
    print(f"Matched by luck (number made 3% too high): {checked.luck.mean():.1%}")
    print("\nMatch rate by where the actual came from:")
    print(checked.groupby("actual_source").status.apply(lambda s: f"{(s == 'match').mean():.1%} of {len(s)}").to_string())
    print("\nNo match, by company:")
    print(checked[checked.status == "no match"].groupby("ticker").guidance_error.agg(["count", "median"])
          .sort_values("count", ascending=False).round(3).to_string())


if __name__ == "__main__":
    main()
