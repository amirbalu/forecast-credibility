-- Fails if guidance was given after the quarter ended or after results were
-- filed. That would be cheating with information from the future.
select *
from {{ ref('fct_guidance_error') }}
where guidance_date >= period_end
   or guidance_date >= actual_filed_date
