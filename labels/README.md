# Hand labels

`hand_labels.csv` is the **answer key** used to grade the AI guidance extraction.
Each row is one earnings press release (8-K Exhibit 99.1), read and labeled **by hand**.

| column | meaning |
|---|---|
| `accession_number` | SEC filing ID of the 8-K |
| `ticker`, `filing_date` | company and date the release was filed |
| `guided_period_label` | the next quarter, as the company names it (e.g. `Q4 FY2027`); filled in even on "no guidance" rows |
| `revenue_guided` | `yes` / `no`: did the release give next-quarter revenue guidance? |
| `rev_low`, `rev_high`, `rev_mid` | revenue guidance range and midpoint |
| `rev_unit` | e.g. `USD billions`, `USD millions` |
| `rev_given_as` | how it was written: `range`, `point plus/minus X%`, `point`, `approximately` |
| `eps_guided` | `yes` / `no`: next-quarter EPS guidance? |
| `eps_basis` | `GAAP` or `non-GAAP` |
| `eps_low`, `eps_high`, `eps_mid` | EPS guidance range and midpoint (USD per share) |
| `notes` | anything unusual: extra week, excluded items, guidance withdrawn, full-year only, etc. |

Rules: label only **next-quarter** guidance (full-year guidance goes in `notes`). If a value isn't stated, leave it blank; never guess.

**If a release guides both GAAP and non-GAAP EPS:** put the **GAAP** range in the `eps_` columns (`eps_basis = GAAP`) and write the non-GAAP range in `notes`. Reason: our "actual" EPS comes from XBRL, which is GAAP only, so GAAP guidance is the apples-to-apples comparison. If a release gives **only** non-GAAP EPS, record it with `eps_basis = non-GAAP`.
Negative numbers in parentheses, like `($0.01)`, are written as `-0.01`.

## Cheat sheet (from the first labeled rows)

- **Search words, in order:** outlook → guidance → estimate → forecast → expect → anticipate. Read the headline first; it often says "raises guidance" or "estimate confirmed."
- **Revenue has many names:** revenue(s), net sales, sales, net revenue, total revenue.
- **$ vs %:** EPS always has a `$` (like $0.43). A number with `%` is a growth rate, not EPS or revenue.
- **Only numbers the company wrote.** Never calculate a range from a growth percentage.
- **"No" row recipe:** `revenue_guided = no`, `eps_guided = no`, `guided_period_label` blank, a short note (e.g. "full-year only: ..." or "outlook given only on conference call").
- **Unsure?** Put `?` in notes and ask. Don't guess.
- **After every save:** `uv run python pipeline/07_check_labels.py`
