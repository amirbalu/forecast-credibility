-- Fails if an "actual" was filed more than 150 days after the quarter ended.
-- By then it may have been restated, which would be look-ahead bias.
select *
from {{ ref('fct_guidance_error') }}
where date_diff('day', period_end, actual_filed_date) > 150
