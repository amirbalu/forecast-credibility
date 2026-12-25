"""Run the backtest exactly as written in BACKTEST_PLAN.md.

Question: do known sandbaggers' stocks beat the market when they report results?
For each calendar quarter: average return of the high-score group minus the low-score
group. Then: is the average of those 20 differences reliably different from zero?

Run:  uv run python pipeline/14_backtest.py
"""
import duckdb
import numpy as np
import pandas as pd

from sec_client import DB_PATH

con = duckdb.connect(str(DB_PATH))
df = con.execute("select * from metrics.fct_event_returns").df()
results = []


def summarize(name: str, per_quarter: pd.Series, unit: float = 100) -> None:
    """Average, standard error and t-statistic across calendar quarters."""
    x = per_quarter.dropna() * unit
    mean, se = x.mean(), x.std(ddof=1) / np.sqrt(len(x))
    results.append({"test": name, "average": mean, "std_error": se, "t_stat": mean / se,
                    "quarters": len(x), "quarters_above_0": int((x > 0).sum())})


def high_minus_low(column: str, group: str = "score_group") -> pd.Series:
    means = df.groupby(["calendar_quarter", group])[column].mean().unstack()
    return means[3] - means[1]


# --- Main test ------------------------------------------------------------------
main = high_minus_low("abnormal_return")
summarize("MAIN: high minus low, vs SPY (%)", main)

# --- Side checks ------------------------------------------------------------------
summarize("1. vs sector funds (%)", high_minus_low("abnormal_vs_sector"))

df["rolling_group"] = df.groupby("calendar_quarter").rolling_score.transform(
    lambda s: pd.qcut(s.rank(method="first"), 3, labels=[1, 2, 3]).astype(int))
summarize("2. rolling score (%)", high_minus_low("abnormal_return", "rolling_group"))

# 3. In each quarter, fit: return = a + b * (size of beat) + c * (company's usual past beat).
#    If investors already expect the usual beat, c should be negative.
have = df.dropna(subset=["guidance_error", "past_typical_error"])
coefs = []
for _, q in have.groupby("calendar_quarter"):
    X = np.column_stack([np.ones(len(q)), q.guidance_error, q.past_typical_error])
    coefs.append(np.linalg.lstsq(X, q.abnormal_return, rcond=None)[0])
coefs = pd.DataFrame(coefs, columns=["a", "beat", "usual_beat"])
summarize("3a. return per 1 point of beat", coefs.beat, unit=1)
summarize("3b. return per 1 point of USUAL beat", coefs.usual_beat, unit=1)

summarize("4. next 20 trading days (%)", high_minus_low("drift_20_days"))
summarize("5. main result after 0.40% costs (%)", main - 0.004)

summary = pd.DataFrame(results)
print(summary.round(2).to_string(index=False))

print("\nEach group on its own (average of quarterly averages, % vs SPY):")
groups = df.groupby(["calendar_quarter", "score_group"]).abnormal_return.mean().unstack() * 100
print(pd.DataFrame({"average": groups.mean(), "t_stat": groups.mean() / (groups.std(ddof=1) / np.sqrt(len(groups)))}).round(2).to_string())

print("\nHigh minus low by quarter (%):")
print((main * 100).round(1).to_string())

quarterly = (main * 100).rename("high_minus_low_pct").reset_index()
con.execute("create or replace table backtest_results as select * from summary")
con.execute("create or replace table backtest_by_quarter as select * from quarterly")
