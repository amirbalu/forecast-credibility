-- Every revenue number companies filed, labeled by how long a period it covers.
with facts as (
    select
        f.cik,
        f.period_start::date as period_start,
        f.period_end::date   as period_end,
        f.filed::date        as filed_date,
        f.value,
        date_diff('day', f.period_start::date, f.period_end::date) as days
    from {{ source('raw', 'xbrl_facts') }} f
    join {{ ref('stg_companies') }} c using (cik)
    where f.unit = 'USD'
      and f.tag <> 'NetIncomeLoss'      -- every other USD tag we downloaded is a revenue tag
)

select
    cik, period_start, period_end, filed_date, value,
    case
        when days between 80 and 100  then 'quarter'
        when days between 260 and 285 then 'nine_months'
        when days between 350 and 380 then 'year'
    end as period_type
from facts
where days between 80 and 100
   or days between 260 and 285
   or days between 350 and 380
