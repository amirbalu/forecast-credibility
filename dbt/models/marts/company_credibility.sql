-- MODEL 2, part 2 (beat/miss rates) and MODEL 3 (sandbagging score).
-- One row per company, using its whole history.
--
-- NOT for the backtest: a whole-history score knows the future. Week 4 needs
-- scores built only from quarters that were already public at the time.
with per_company as (
    select
        cik, ticker, sector_group,
        count(*)        as quarters,
        min(period_end) as first_quarter,
        max(period_end) as last_quarter,

        -- Model 2: share of quarters above / inside / below the range
        avg((outcome = 'above')::int)  filter (where outcome <> 'no_range') as above_range_rate,
        avg((outcome = 'inside')::int) filter (where outcome <> 'no_range') as inside_range_rate,
        avg((outcome = 'below')::int)  filter (where outcome <> 'no_range') as below_range_rate,

        -- Ingredients for Model 3, measured against the midpoint
        median(guidance_error)               as typical_error,
        avg((guidance_error > 0)::int)       as beat_rate,
        avg((guidance_error < 0)::int)       as miss_rate
    from {{ ref('fct_guidance_outcome') }}
    group by cik, ticker, sector_group
),

spread as (
    -- How far a normal quarter strays from the company's own typical error.
    -- Small = predictable, even if it always beats.
    select o.cik, median(abs(o.guidance_error - p.typical_error)) as unpredictability
    from {{ ref('fct_guidance_outcome') }} o
    join per_company p using (cik)
    group by o.cik
)

select
    p.*,
    s.unpredictability,
    p.quarters >= 8 as enough_history,      -- two years; fewer is too little to judge
    -- Sandbagging score, in percentage points:
    --   how much they typically beat by  x  how one-sided the beats are.
    -- Beats 3% every quarter -> 3.0.  Random hits and misses -> about 0.
    -- Negative = usually falls short of its own guidance.
    case when p.quarters >= 8
         then 100 * p.typical_error * abs(p.beat_rate - p.miss_rate)
    end as sandbagging_score
from per_company p
join spread s using (cik)
