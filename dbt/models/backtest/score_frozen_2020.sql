-- The score for the backtest: Model 3's formula, using ONLY results that were
-- filed with the SEC by December 31, 2020. It never changes after that date.
with known as (
    select cik, ticker, sector_group, guidance_error
    from {{ ref('fct_guidance_error') }}
    where actual_filed_date <= date '2020-12-31'
),

scored as (
    select
        cik, ticker, sector_group,
        count(*) as quarters,
        100 * median(guidance_error)
            * abs(avg((guidance_error > 0)::int) - avg((guidance_error < 0)::int)) as score
    from known
    group by cik, ticker, sector_group
    having count(*) >= 8
)

select
    *,
    -- three equal groups: 1 = lowest scores, 3 = biggest sandbaggers
    ntile(3) over (order by score, ticker) as score_group
from scored
