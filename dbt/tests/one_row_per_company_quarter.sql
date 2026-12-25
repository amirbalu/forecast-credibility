-- Fails if any company-quarter appears twice.
select cik, period_end, count(*) as n
from {{ ref('fct_guidance_error') }}
group by cik, period_end
having count(*) > 1
