-- MODEL 2, part 1: label each quarter by where the actual landed.
--   above / inside / below the company's guided range.
--   'no_range' = the company guided a single number, so there is no range to land in.
select
    *,
    case
        when guided_low = guided_high     then 'no_range'
        when actual_revenue > guided_high then 'above'
        when actual_revenue < guided_low  then 'below'
        else 'inside'
    end as outcome
from {{ ref('fct_guidance_error') }}
