-- Fails if above + inside + below doesn't add up to 100% for a company.
select *
from {{ ref('company_credibility') }}
where above_range_rate is not null
  and abs(above_range_rate + inside_range_rate + below_range_rate - 1) > 0.000001
