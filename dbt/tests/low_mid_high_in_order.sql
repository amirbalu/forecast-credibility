-- Fails if a guidance range is out of order.
select *
from {{ ref('fct_guidance_error') }}
where not (guided_low <= guided_mid and guided_mid <= guided_high)
