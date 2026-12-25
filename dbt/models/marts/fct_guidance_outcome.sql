-- MODEL 2, part 1: label each quarter by where the actual landed.
--   above / inside / below the company's guided range.
--   'no_range' = the company guided a single number, or only one end ("at least $X"),
--   so there is no full range to land in.
select
    *,
    case
        when guided_low is null or guided_high is null
             or guided_low = guided_high  then 'no_range'
        when actual_revenue > guided_high then 'above'
        when actual_revenue < guided_low  then 'below'
        else 'inside'
    end as outcome
from {{ ref('fct_guidance_error') }}
