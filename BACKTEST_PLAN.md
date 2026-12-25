# Backtest plan (written December 23, 2026, before looking at any stock returns)

Writing the rules first stops me from trying many versions and keeping the one that looks best.
If anything changes later, it gets added under "Changes" with the reason. Nothing above gets edited.

## Question
Some companies beat their own guidance again and again. By the end of 2020 anyone could see who they were.
Does the stock market already expect those beats, or is it still surprised every quarter?

## Setup
- **Score:** the sandbagging score, using only results filed with the SEC by December 31, 2020. Frozen after that. Needs 8+ quarters.
- **Groups:** 66 companies split into three equal groups of 22 by score.
- **Test period:** every results release from 2021 through 2025 (1,317 releases, 20 calendar quarters).
- **Day 0:** the first trading day whose close comes after the release. A 7am release uses that day; a 4:20pm release uses the next trading day.
- **Return:** from the close two trading days before day 0 to the close one day after it (three trading days: -1, 0, +1), minus the same return for SPY (the S&P 500 fund). Prices are adjusted for splits and dividends.

## Main test (the only one that decides the answer)
For each calendar quarter: average return of the high-score group minus average return of the low-score group.
Then average those 20 differences and compute a t-statistic (average / standard error).

- **Average above 0 and t of 2 or more:** the market seems to be surprised by predictable beats.
- **Anything else:** no evidence that it is. That fits a market that already expects them, but doesn't prove it.

Either answer gets published.

## Side checks (reported, but they can't change the answer)
1. Compare with sector funds instead of SPY (XLK, SMH, XLI). The high group is mostly software, so this checks we aren't just measuring software stocks.
2. Use the rolling score, which keeps learning after 2020.
3. For the same size beat, do known sandbaggers get a smaller price reaction?
4. Returns over the 20 trading days after the reaction, to see if prices keep drifting.
5. Main result minus trading costs of 0.40% per quarter (assumed: 0.10% for each of four trades, buying and selling both groups).

## Known limits
- **Survivorship bias:** companies were chosen by 2025 revenue, so ones that failed, shrank or were bought are missing.
- **Small sample:** 66 companies and 20 quarters. Only a fairly large effect could be detected.
- **Overlap:** only companies that give revenue guidance in dollars, mostly tech.
- **AI extraction errors:** small in my hand-label test, but not zero.

## What I had already seen when I wrote this
Guidance results for 2021-2025 (the high group kept beating more often). No returns for any group.

## Changes
None.
