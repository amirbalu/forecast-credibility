-- How each stock moved around its results release, compared with the market.
-- Follows BACKTEST_PLAN.md exactly.
with calendar as (
    -- number the trading days, so "one day later" skips weekends and holidays
    select date, row_number() over (order by date) as day_no
    from {{ source('raw', 'prices') }}
    where ticker = 'SPY'
),

prices as (
    select p.ticker, c.day_no, p.adj_close
    from {{ source('raw', 'prices') }} p
    join calendar c using (date)
),

events as (
    select
        e.*,
        case sector_group when 'Semiconductors' then 'SMH'
                          when 'Industrials'    then 'XLI'
                          else 'XLK' end as sector_fund,
        -- Day 0 = first trading day whose 4pm close comes after the release
        (select min(c.day_no) from calendar c
         where c.date > e.accepted_et::date
            or (c.date = e.accepted_et::date and e.accepted_et::time < time '16:00')) as day0
    from {{ ref('fct_backtest_events') }} e
)

select
    e.*,
    c.date as day0_date,
    s1.adj_close / s0.adj_close - 1 as stock_return,
    m1.adj_close / m0.adj_close - 1 as market_return,
    (s1.adj_close / s0.adj_close) - (m1.adj_close / m0.adj_close) as abnormal_return,
    (s1.adj_close / s0.adj_close) - (f1.adj_close / f0.adj_close) as abnormal_vs_sector,
    (s2.adj_close / s1.adj_close) - (m2.adj_close / m1.adj_close) as drift_20_days
from events e
join calendar c on c.day_no = e.day0
left join prices s0 on s0.ticker = e.ticker      and s0.day_no = e.day0 - 2   -- stock, before
left join prices s1 on s1.ticker = e.ticker      and s1.day_no = e.day0 + 1   -- stock, after
left join prices s2 on s2.ticker = e.ticker      and s2.day_no = e.day0 + 21  -- stock, 20 days later
left join prices m0 on m0.ticker = 'SPY'         and m0.day_no = e.day0 - 2   -- market
left join prices m1 on m1.ticker = 'SPY'         and m1.day_no = e.day0 + 1
left join prices m2 on m2.ticker = 'SPY'         and m2.day_no = e.day0 + 21
left join prices f0 on f0.ticker = e.sector_fund and f0.day_no = e.day0 - 2   -- sector fund
left join prices f1 on f1.ticker = e.sector_fund and f1.day_no = e.day0 + 1
