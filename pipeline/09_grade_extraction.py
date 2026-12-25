"""
Step 9: grade Claude's extractions against your hand labels.

    uv run python pipeline/09_grade_extraction.py --model haiku

For every release you labeled, it checks:
  - revenue_guided: did Claude say yes/no the same as you?
  - revenue numbers: same low / high / midpoint (after converting millions vs
    billions), within 0.5%
  - eps_guided, eps_basis, and EPS low / high / midpoint, within half a cent
A release counts as FULLY CORRECT only if every one of those matches.

It prints the scores and lists every disagreement with Claude's evidence
sentence, so you can decide who was right: sometimes the label is the mistake.
"""

import argparse
import math
from pathlib import Path

import duckdb

PROJECT_DIR = Path(__file__).resolve().parent.parent
DB_PATH = PROJECT_DIR / "data" / "forecast.duckdb"
MODELS = {"haiku": "claude-haiku-5-5", "sonnet": "claude-sonnet-5-5", "opus": "claude-opus-5-5"}
UNIT_TO_MILLIONS = {"USD millions": 1, "USD billions": 1000}


def to_common_unit(value, unit):
    """Revenue in USD millions, so '1.6 billion' and '1,600 million' compare equal."""
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return None
    return value * UNIT_TO_MILLIONS.get(unit, 1)


def close(a, b, rel=0.005, abs_tol=0.0):
    if a is None and b is None:
        return True
    if a is None or b is None:
        return False
    return math.isclose(a, b, rel_tol=rel, abs_tol=abs_tol)


def is_blank(v):
    return v is None or (isinstance(v, float) and math.isnan(v))


def grade_row(r):
    """Return a dict of field -> True/False for one release."""
    g = {}
    human_rev = r["h_revenue_guided"] == "yes"
    human_eps = r["h_eps_guided"] == "yes"
    g["revenue_guided"] = human_rev == bool(r["revenue_guided"])
    g["eps_guided"] = human_eps == bool(r["eps_guided"])

    if human_rev and r["revenue_guided"]:
        same_kind = (r["h_rev_unit"] == "% YoY growth") == (r["rev_unit"] == "% YoY growth")
        for part in ["low", "high", "mid"]:
            h = to_common_unit(r[f"h_rev_{part}"], r["h_rev_unit"])
            a = to_common_unit(r[f"rev_{part}"], r["rev_unit"])
            g[f"rev_{part}"] = same_kind and close(h, a)

    if human_eps and r["eps_guided"]:
        g["eps_basis"] = r["h_eps_basis"] == r["eps_basis"]
        for part in ["low", "high", "mid"]:
            h, a = r[f"h_eps_{part}"], r[f"eps_{part}"]
            h = None if is_blank(h) else h
            a = None if is_blank(a) else a
            g[f"eps_{part}"] = close(h, a, rel=0, abs_tol=0.0051)
    return g


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", choices=MODELS, default="opus")
    parser.add_argument("--prompt-version", default="v1")
    args = parser.parse_args()
    model_id = MODELS[args.model]

    with duckdb.connect(str(DB_PATH), read_only=True) as con:
        df = con.sql(f"""
            SELECT a.*,
                   h.revenue_guided AS h_revenue_guided, h.eps_guided AS h_eps_guided,
                   h.rev_low AS h_rev_low, h.rev_high AS h_rev_high, h.rev_mid AS h_rev_mid, h.rev_unit AS h_rev_unit,
                   h.eps_basis AS h_eps_basis, h.eps_low AS h_eps_low, h.eps_high AS h_eps_high, h.eps_mid AS h_eps_mid,
                   h.filing_date, h.sector_group, h.release_url
            FROM ai_extractions a
            JOIN hand_labels h USING (accession_number)
            WHERE a.model = '{model_id}' AND a.prompt_version = '{args.prompt_version}'
              AND h.revenue_guided IN ('yes', 'no')        -- only releases you labeled
              AND a.stop_reason <> 'refusal'
            ORDER BY h.filing_date
        """).df()

    if df.empty:
        print(f"No extractions to grade for {model_id} ({args.prompt_version}). Run 08 with --run first.")
        return

    rows = df.to_dict("records")
    grades = [grade_row(r) for r in rows]
    n = len(rows)

    def pct(k, d):
        return f"{k}/{d} = {100 * k / d:.0f}%" if d else "n/a"

    fully = sum(all(g.values()) for g in grades)
    print(f"Model {model_id}, prompt {args.prompt_version}: {n} labeled releases graded\n")
    print(f"FULLY CORRECT (every field matches your label): {pct(fully, n)}\n")
    for field in ["revenue_guided", "rev_mid", "rev_low", "rev_high", "eps_guided", "eps_basis", "eps_mid", "eps_low", "eps_high"]:
        checked = [g[field] for g in grades if field in g]
        print(f"  {field:15} {pct(sum(checked), len(checked))}")

    by_sector = {}
    for r, g in zip(rows, grades):
        s = by_sector.setdefault(r["sector_group"], [0, 0])
        s[0] += all(g.values())
        s[1] += 1
    print("\nFully correct by sector:")
    for sector, (k, d) in sorted(by_sector.items()):
        print(f"  {sector:24} {pct(k, d)}")

    print(f"\nTokens: {df.input_tokens.sum():,} in, {df.output_tokens.sum():,} out "
          f"(avg {df.output_tokens.mean():,.0f} out per release); cost ${df.cost_usd.sum():.2f}")

    print("\n---------- Disagreements (who is right? check the release) ----------")
    for r, g in zip(rows, grades):
        wrong = [f for f, ok in g.items() if not ok]
        if not wrong:
            continue
        print(f"\n{r['ticker']} {r['filing_date']}  wrong: {', '.join(wrong)}")
        print(f"  you:    rev {r['h_revenue_guided']} {r['h_rev_low']}-{r['h_rev_high']} (mid {r['h_rev_mid']}) {r['h_rev_unit']} | "
              f"eps {r['h_eps_guided']} {r['h_eps_basis']} {r['h_eps_low']}-{r['h_eps_high']}")
        print(f"  Claude: rev {'yes' if r['revenue_guided'] else 'no'} {r['rev_low']}-{r['rev_high']} (mid {r['rev_mid']}) {r['rev_unit']} | "
              f"eps {'yes' if r['eps_guided'] else 'no'} {r['eps_basis']} {r['eps_low']}-{r['eps_high']}")
        evidence = (r["evidence"] or "").replace("\n", " ")
        print(f"  evidence: {evidence[:400]}")
        print(f"  {r['release_url']}")


if __name__ == "__main__":
    main()
