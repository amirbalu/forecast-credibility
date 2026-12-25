-- One row per company per quarter: revenue AS FIRST REPORTED.
--
-- 1. First filing only. Companies restate old quarters later; using the restated
--    number would leak the future into our history (look-ahead bias).
-- 2. If a filing has several revenue tags (total, goods only, ...), take the
--    largest: normally the total. A few companies also tag a figure ABOVE the
--    total (before removing sales between their own divisions); for those the
--    seed file revenue_rule_overrides says to take the smallest instead.
-- 3. Q4 is rarely reported by itself, so Q4 = full year - first nine months.
with by_filing as (
    select
        f.cik, f.period_type, f.period_start, f.period_end, f.filed_date,
        case when any_value(o.ticker) is not null
             -- ignore values under half the largest: those are filed in the wrong units
             then min(f.value) filter (where f.value >= 0.5 * f.largest)
             else max(f.value) end as revenue
    from (
        select *, max(value) over (partition by cik, period_start, period_end, filed_date) as largest
        from {{ ref('stg_revenue_facts') }}
    ) f
    join {{ ref('stg_companies') }} c using (cik)
    left join {{ ref('revenue_rule_overrides') }} o on o.ticker = c.ticker
    group by f.cik, f.period_type, f.period_start, f.period_end, f.filed_date
),

first_filed as (
    select *
    from by_filing
    qualify row_number() over (
        partition by cik, period_type, period_end
        order by filed_date, period_start
    ) = 1
),

reported as (
    select q.cik, q.period_end, q.revenue, q.filed_date, 'reported' as source
    from first_filed q
    left join first_filed y
      on y.cik = q.cik and y.period_end = q.period_end and y.period_type = 'year'
    where q.period_type = 'quarter'
      -- a "quarter" as big as the whole year is a mislabeled annual number
      and (y.revenue is null or y.revenue <= 0 or q.revenue < 0.9 * y.revenue)
),

derived_q4 as (
    select
        y.cik, y.period_end,
        y.revenue - n.revenue as revenue,
        y.filed_date,
        'derived_q4' as source
    from first_filed y
    join first_filed n
      on  n.cik = y.cik
      and n.period_type = 'nine_months'
      and abs(date_diff('day', y.period_start, n.period_start)) <= 3   -- same fiscal year
    where y.period_type = 'year'
),

candidates as (
    select * from reported
    union all
    select * from derived_q4
)

-- Prefer a number published within 150 days of the quarter's end; a later one may
-- already be restated. Between two timely numbers, prefer the directly reported one.
select *
from candidates
qualify row_number() over (
    partition by cik, period_end
    order by (date_diff('day', period_end, filed_date) <= 150) desc,
             (source = 'reported') desc,
             filed_date
) = 1
