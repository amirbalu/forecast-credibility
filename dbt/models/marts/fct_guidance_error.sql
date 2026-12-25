-- MODEL 1: guidance error. One row per company per quarter.
--   guidance error = (actual - guidance midpoint) / guidance midpoint
--   positive = the company beat its own guidance
select
    ticker,
    sector_group,
    cik,
    period_end,
    guided_period_label,
    guidance_date,
    actual_filed_date,
    guided_low,
    guided_mid,
    guided_high,
    actual_revenue,
    actual_source,
    (actual_revenue - guided_mid) / guided_mid as guidance_error,
    accession_number
from {{ ref('int_guidance_matched') }}
where exclusion_reason is null
