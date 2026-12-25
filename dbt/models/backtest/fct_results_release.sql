-- When did investors first see each quarter's results? One row per company-quarter:
-- the first earnings release after the quarter ended.
with candidates as (
    select
        q.cik, q.period_end, t.accession_number, t.accepted_et,
        case
            when t.accepted_et::time < time '09:30' then 'before open'
            when t.accepted_et::time < time '16:00' then 'during trading'
            else 'after close'
        end as release_timing
    from {{ ref('int_quarterly_revenue') }} q
    join {{ source('raw', 'release_times') }} t
      on  t.cik = q.cik
      and t.accepted_et::date > q.period_end
      and t.accepted_et::date <= q.period_end + 100
    qualify row_number() over (partition by q.cik, q.period_end order by t.accepted_et) = 1
)
select *
from candidates
-- if one release was picked for two quarters, it belongs to the more recent one
qualify row_number() over (partition by accession_number order by period_end desc) = 1
