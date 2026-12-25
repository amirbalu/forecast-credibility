-- Every results release in the test period (2021-2025) by a company with a frozen
-- score. Stock returns get added once we have prices.
with events as (
    select r.*, s.ticker, s.sector_group, s.score, s.score_group
    from {{ ref('fct_results_release') }} r
    join {{ ref('score_frozen_2020') }} s using (cik)
    where r.accepted_et::date between date '2021-01-01' and date '2025-12-31'
),

rolling as (
    -- Backup version of the score: uses everything filed before this release, so it
    -- keeps learning. Only for checking that the main result isn't a fluke.
    select
        e.accession_number,
        count(*) as prior_quarters,
        median(g.guidance_error) as past_typical_error,
        100 * median(g.guidance_error)
            * abs(avg((g.guidance_error > 0)::int) - avg((g.guidance_error < 0)::int)) as rolling_score,
        max(g.actual_filed_date) as newest_info_used
    from events e
    join {{ ref('fct_guidance_error') }} g
      on g.cik = e.cik and g.actual_filed_date < e.accepted_et::date
    group by e.accession_number
)

select
    e.*,
    year(e.accepted_et) || '-Q' || quarter(e.accepted_et) as calendar_quarter,
    r.prior_quarters, r.past_typical_error, r.rolling_score, r.newest_info_used,
    g.guidance_error        -- how this quarter actually came out (empty if no usable guidance)
from events e
left join rolling r using (accession_number)
left join {{ ref('fct_guidance_error') }} g on g.cik = e.cik and g.period_end = e.period_end
