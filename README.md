# Forecast Credibility

**When a company tells investors what next quarter's revenue will be, how close does it land? And does the stock market already know who lowballs?**

I read 9,199 earnings releases with the Claude API, compared each company's revenue guidance with what it later reported, scored companies on how predictably they beat their own guidance, and tested whether that score says anything about their stock.

**[See the interactive dashboard on Tableau Public](https://public.tableau.com/app/profile/amir.balu1545/viz/DoCompaniesLowballTheirOwnForecasts/Dashboard1)**

## What I found

1. **Companies guide low.** Actual revenue beat the midpoint of the company's own guidance **86.5%** of the time (3,215 company-quarters, 120 companies, 2015–2026). When a range was given, 57% of results landed above it, 39% inside and 5% below.
2. **It is a habit, and it is predictable.** Companies with the highest scores at the end of 2020 went on to beat their midpoint **96%** of the time in 2021–2025, against **82%** for the lowest-scoring group.
3. **I found no reliable stock advantage.** Around earnings, the high-score group did 0.50 percentage points better than the low-score group, but that is well within normal noise (**t = 1.05**; my rule, set beforehand, required 2).

A side check suggests why. For the same size beat, stocks rose less when the company usually beats, as if investors discount roughly half of a beat they expected. This is supporting evidence, not proof.

## How it works

```mermaid
flowchart LR
    A[SEC earnings releases] --> B[Claude API<br>reads the guidance]
    C[SEC financial data<br>reported revenue] --> D[dbt + DuckDB<br>match, clean, test]
    B --> D
    D --> E[Sandbagging score]
    F[Stock prices] --> G[Backtest<br>2021–2025]
    E --> G
```

**Tools:** Python, SQL, DuckDB, dbt, Claude API (Haiku 5.5), pandas, Tableau

| Step | What happens |
|---|---|
| Choose companies | 215 US-listed tech, semiconductor and industrial companies with at least $2 billion in 2025 revenue |
| Extract guidance | Claude reads each release and returns next-quarter guidance in a fixed format. All 9,199 cost $7.76 |
| Get actuals | Revenue as **first reported** to the SEC, not later restated figures |
| Score | Typical (median) beat × how one-sided the beats are. Beating by 3% every quarter scores 3.0; random hits and misses score about 0 |
| Backtest | Score frozen at the end of 2020, then tested on 1,317 releases from 2021–2025 |

## Why trust the numbers

- **The AI was graded.** I labeled 96 releases by hand. Claude matched every field on 95 of them.
- **The actuals were checked against a second source.** 99.2% of the 3,206 I could check also appear in the company's own results press release.
- **No peeking at the future.** Scores use only results already filed at the time, and an automated test fails if that is ever broken.
- **The test rules came first.** [BACKTEST_PLAN.md](BACKTEST_PLAN.md) was written before I downloaded stock returns.
- **Nothing is silently dropped.** Every excluded row keeps its reason in `int_guidance_matched`.

## Limitations

- **Survivorship bias:** companies were chosen by 2025 revenue, so ones that failed, shrank or were acquired are missing.
- **Small sample:** the backtest has 66 companies and 20 quarters. It could miss a small effect, so "no reliable evidence" does not mean "no effect".
- **A high score is not proof of intent.** Fast growth or acquisitions can also cause beats. I reviewed mergers by hand only where the error was above 25%.
- **Coverage:** only guidance given in dollars in the press release counts. Guidance given on a call, or only as a growth rate, is missed.
- **Extraction errors:** rare in my test, but not zero.
- **Trading costs** are an assumption: 0.10% per trade. After them, the 0.50-point difference shrinks to 0.10.

This is a learning project, not investment advice.

## Run it yourself

You need [uv](https://docs.astral.sh/uv/), a [Claude API key](https://platform.claude.com) and a free [Tiingo](https://www.tiingo.com) key. Copy `.env.example` to `.env` and fill it in.

```bash
# 1. Companies, SEC data and releases
uv run python pipeline/01_companies.py
uv run python pipeline/02_profiles.py
uv run python pipeline/03_universe.py
uv run python pipeline/04_financials.py
uv run python pipeline/05_find_releases.py
uv run python pipeline/06_label_sample.py

# 2. Extract guidance (submit costs money and asks first)
uv run python pipeline/07_check_labels.py
uv run python pipeline/08_extract_guidance.py --model haiku --run
uv run python pipeline/09_grade_extraction.py --model haiku
uv run python pipeline/10_extract_all.py download
uv run python pipeline/10_extract_all.py submit
uv run python pipeline/10_extract_all.py collect

# 3. Build the scores, then get prices (run 13 again after an hour: the free plan has an hourly limit)
uv run python pipeline/12_release_times.py
(cd dbt && uv run dbt build --exclude "fct_event_returns+")
uv run python pipeline/13_prices.py

# 4. Build everything, check the actuals, run the backtest
(cd dbt && uv run dbt build)
uv run python pipeline/11_verify_actuals.py
uv run python pipeline/14_backtest.py

# 5. Save the files behind the Tableau dashboard
uv run python pipeline/15_export_dashboard.py
```

Results can shift slightly if you rebuild later, because the company list and SEC data keep updating. Price data is not included: Tiingo's free plan is for personal use.

## What's in the repo

| Folder | Contents |
|---|---|
| `pipeline/` | Python scripts, numbered in order |
| `dbt/` | SQL models and tests |
| `labels/` | My hand-labeled answer key |
| `dashboard/` | The two data files behind the Tableau dashboard |

I built this with Claude Code as a coding assistant. I labeled the answer key myself, with help on a few early rows while learning the format.
