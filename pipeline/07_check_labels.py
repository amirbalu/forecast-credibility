"""
Step 7: check the hand labels and load them into the database.

Run this every time you save labels/hand_labels.csv:
    uv run python pipeline/07_check_labels.py

It does three things:
  1. REPAIR what Excel changes when it saves a CSV:
       - text encoding (Excel on Mac saves "Mac Roman", so a dash becomes garbage)
       - dates (2015-01-22 turns into 1/22/15)
       - Windows line endings and stray spaces
     and writes the file back in the standard format (UTF-8, ISO dates).
  2. CHECK each labeled row for mistakes (missing values, a midpoint that
     doesn't match, EPS that looks like a percentage, ...) and prints them.
  3. LOAD the labels into the DuckDB table `hand_labels`, where Week 2's
     grading step will compare them to what the AI extracted.

It never changes your answers, only their formatting.
"""

import io
from pathlib import Path

import duckdb
import pandas as pd

PROJECT_DIR = Path(__file__).resolve().parent.parent
LABELS_CSV = PROJECT_DIR / "labels" / "hand_labels.csv"
DB_PATH = PROJECT_DIR / "data" / "forecast.duckdb"

NUMBER_COLUMNS = ["rev_low", "rev_high", "rev_mid", "eps_low", "eps_high", "eps_mid"]


# ---------- 1. Repair ----------

# Excel can mix two old encodings in one file: Windows (a dash is byte 0x96)
# and Mac Roman (a dash is byte 0xD0). We decode as Windows, then turn the
# Mac Roman punctuation bytes back into punctuation. (In Windows encoding those
# bytes are accented capitals like "Ð", which never appear in these labels.)
MAC_ROMAN_PUNCTUATION = str.maketrans({"Ð": "–", "Ñ": "—", "Ò": "“", "Ó": "”", "Ô": "‘", "Õ": "’"})


def read_any_encoding(path):
    """Read the CSV whether it's UTF-8 or one of Excel's older encodings."""
    raw = path.read_bytes()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252").translate(MAC_ROMAN_PUNCTUATION)
    return pd.read_csv(io.StringIO(text), dtype=str, keep_default_na=False)


def to_iso_date(value):
    """'1/22/15' or '2015-01-22' -> '2015-01-22'."""
    for fmt in ["%Y-%m-%d", "%m/%d/%y", "%m/%d/%Y"]:
        try:
            return pd.to_datetime(value, format=fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return value  # leave it alone; the checks below will flag it


df = read_any_encoding(LABELS_CSV)
df = df.apply(lambda col: col.str.strip())          # stray spaces
df["filing_date"] = df["filing_date"].map(to_iso_date)
for col in ["revenue_guided", "eps_guided", "rev_given_as"]:
    df[col] = df[col].str.lower()                    # Yes/yes, Range/range
df["eps_basis"] = df["eps_basis"].replace({"gaap": "GAAP", "non-gaap": "non-GAAP", "Non-GAAP": "non-GAAP"})

# Write it back: UTF-8, normal line endings, ISO dates.
df.to_csv(LABELS_CSV, index=False, encoding="utf-8", lineterminator="\n")


# ---------- 2. Check ----------

problems = []

def problem(row, message):
    problems.append(f"  {row.ticker:6} {row.filing_date}  {message}")

def num(value):
    return float(value) if value != "" else None

for _, row in df.iterrows():
    if row.revenue_guided == "" and row.eps_guided == "":
        continue  # not labeled yet

    for col in ["revenue_guided", "eps_guided"]:
        if row[col] not in ("yes", "no"):
            problem(row, f"{col} should be yes or no (found '{row[col]}')")

    for col in NUMBER_COLUMNS:
        if row[col] != "":
            try:
                float(row[col])
            except ValueError:
                problem(row, f"{col} is not a number: '{row[col]}'")

    if row.revenue_guided == "yes":
        if row.guided_period_label == "":
            problem(row, "revenue guided, but guided_period_label is blank")
        if "" in (row.rev_mid, row.rev_unit, row.rev_given_as):
            problem(row, "revenue guided, but rev_mid / rev_unit / rev_given_as is blank")

    if row.eps_guided == "yes":
        if row.eps_basis not in ("GAAP", "non-GAAP"):
            problem(row, f"eps_basis should be GAAP or non-GAAP (found '{row.eps_basis}')")
        if row.eps_mid == "":
            problem(row, "EPS guided, but eps_mid is blank")

    # Midpoint should be (low + high) / 2.
    for prefix in ["rev", "eps"]:
        try:
            low, high, mid = (num(row[f"{prefix}_{p}"]) for p in ["low", "high", "mid"])
        except ValueError:
            continue
        if None not in (low, high, mid):
            # Allow rounding to the cent: (2.60 + 3.01) / 2 = 2.805, written as 2.80 is fine.
            if abs((low + high) / 2 - mid) > max(0.006, 0.001 * abs(mid)):
                problem(row, f"{prefix}_mid {mid} is not ({low} + {high}) / 2")
            if low > high:
                problem(row, f"{prefix}_low is bigger than {prefix}_high")

    # Quarterly EPS above $20 is almost always a typo or a percentage.
    try:
        if row.eps_mid != "" and abs(float(row.eps_mid)) > 20:
            problem(row, f"eps_mid {row.eps_mid} looks too big for quarterly EPS")
    except ValueError:
        pass


# ---------- 3. Load ----------

labeled = df[(df.revenue_guided != "") | (df.eps_guided != "")]
labels_df = df.copy()
for col in NUMBER_COLUMNS:
    labels_df[col] = pd.to_numeric(labels_df[col], errors="coerce")
labels_df["filing_date"] = pd.to_datetime(labels_df["filing_date"], errors="coerce").dt.date

with duckdb.connect(str(DB_PATH)) as con:
    con.execute("CREATE OR REPLACE TABLE hand_labels AS SELECT * FROM labels_df")

print(f"Labeled so far: {len(labeled)} of {len(df)} releases")
print(f"  revenue guidance yes: {(labeled.revenue_guided == 'yes').sum()}, no: {(labeled.revenue_guided == 'no').sum()}")
print(f"Saved the cleaned file and loaded table hand_labels ({len(df)} rows).")
print()
if problems:
    print(f"Please look at these {len(problems)} item(s):")
    print("\n".join(problems))
else:
    print("No problems found.")
