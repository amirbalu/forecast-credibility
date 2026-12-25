"""
Shared pieces of the guidance extraction: the prompt, the answer format,
prices and the results table. Used by 08 (test on hand-labeled releases) and
10 (full run with the Batch API), so both use exactly the same prompt.
"""

from typing import Literal, Optional

from pydantic import BaseModel, Field

# Bump this whenever the prompt or the answer format changes, so results from
# different prompt versions are never mixed up.
PROMPT_VERSION = "v1"

MODELS = {
    "haiku": "claude-haiku-5-5",
    "sonnet": "claude-sonnet-5-5",
    "opus": "claude-opus-5-5",
}

# USD per million tokens (input, output), Anthropic list prices, Nov 2026.
# Thinking tokens are billed as output tokens.
PRICES = {
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-opus-5-5": (4.00, 20.00),
}


# ---------- The answer format ----------

class Guidance(BaseModel):
    """Next-quarter guidance found in one earnings release."""

    evidence: str = Field(description="The exact sentence(s) from the release you used, copied word for word. Empty string if there is no next-quarter guidance.")
    guided_period_label: Optional[str] = Field(description="The NEXT fiscal quarter, as the company names it, written like 'Q3 FY2015'. Fill it in even if there is no guidance.")
    revenue_guided: bool
    rev_low: Optional[float]
    rev_high: Optional[float]
    rev_mid: Optional[float]
    rev_unit: Optional[Literal["USD millions", "USD billions", "% YoY growth"]]
    rev_given_as: Optional[str] = Field(description="How it was written, e.g. 'range', 'point plus/minus 3%', 'point plus/minus $75m', 'point (approximately)', 'yoy growth range'.")
    eps_guided: bool
    eps_basis: Optional[Literal["GAAP", "non-GAAP"]]
    eps_low: Optional[float]
    eps_high: Optional[float]
    eps_mid: Optional[float]
    notes: Optional[str] = Field(description="Anything unusual: the other EPS basis, full-year guidance, extra week, excluded items, guidance withdrawn.")


SYSTEM_PROMPT = """You read company earnings press releases (SEC 8-K Exhibit 99.1) and extract the company's guidance for the NEXT fiscal quarter. Your answers are compared against careful hand labels, so follow these rules exactly.

WHAT COUNTS
- Only guidance for the next fiscal quarter (the quarter after the one being reported) goes in the revenue and EPS fields.
- Full-year guidance, long-term targets, and segment-only guidance do NOT count. Mention full-year guidance briefly in notes.
- If the release says the outlook will only be discussed on the conference call, or gives no next-quarter numbers, set revenue_guided and eps_guided to false and leave the number fields null.
- Revenue has many names: revenue(s), net revenue, net sales, sales, total revenue. Bookings, orders, backlog and gross margin are NOT revenue.

REVENUE
- rev_low / rev_high / rev_mid in the unit the company uses: "USD millions" or "USD billions".
- A range ("$238 million to $240 million"): low and high as written, mid = (low + high) / 2.
- A point plus/minus ("$130.0 billion, plus or minus 3%" or "$1.625 billion +/- $75 million"): mid = the point, low and high = point minus/plus the amount. Express them in the same unit as the point.
- A single point ("approximately $18.2 billion"): low = high = mid = that number.
- If revenue is guided ONLY as a growth percentage (e.g. "up 4% to 6% year over year") with no dollar amount: revenue_guided = true, rev_unit = "% YoY growth", and the percentages as numbers (4, 6, 5). Never convert a percentage into dollars yourself.

EPS
- Earnings per share in USD per share. Write a loss in parentheses like ($0.01) as -0.01.
- If BOTH GAAP and non-GAAP EPS are guided: put the GAAP range in the eps fields with eps_basis = "GAAP", and write the non-GAAP range in notes.
- If only non-GAAP (also called adjusted, pro forma) EPS is guided: use it, with eps_basis = "non-GAAP".
- EPS always comes with a $ sign. A number followed by % is a growth rate, never EPS. Net income guidance is not EPS.
- Single point EPS: low = high = mid.

GENERAL
- Only use numbers the company wrote. Never estimate or calculate guidance from other figures (the plus/minus and midpoint arithmetic above is the only math allowed).
- evidence: copy the sentence(s) you used word for word, so a person can check you.
- guided_period_label: the next fiscal quarter in the company's own fiscal-year naming, like "Q4 FY2027". Fill it in even when there is no guidance."""


def user_message(ticker: str, filing_date, text: str) -> str:
    return (
        f"Company ticker: {ticker}\n"
        f"Release filed with the SEC on: {filing_date}\n\n"
        f"<release>\n{text}\n</release>"
    )


def make_table(con):
    con.execute("""
        CREATE TABLE IF NOT EXISTS ai_extractions (
            prompt_version VARCHAR, model VARCHAR, effort VARCHAR,
            accession_number VARCHAR, ticker VARCHAR,
            guided_period_label VARCHAR, revenue_guided BOOLEAN,
            rev_low DOUBLE, rev_high DOUBLE, rev_mid DOUBLE, rev_unit VARCHAR, rev_given_as VARCHAR,
            eps_guided BOOLEAN, eps_basis VARCHAR,
            eps_low DOUBLE, eps_high DOUBLE, eps_mid DOUBLE,
            notes VARCHAR, evidence VARCHAR,
            stop_reason VARCHAR, input_tokens INTEGER, output_tokens INTEGER,
            cost_usd DOUBLE, extracted_at TIMESTAMP
        )
    """)


def cost(model_id, input_tokens, output_tokens):
    price_in, price_out = PRICES[model_id]
    return (input_tokens * price_in + output_tokens * price_out) / 1_000_000
