-- Fails if guidance and actual differ by more than 2x: that's a units mix-up,
-- not a forecasting miss. (Catches things like $4.80 billion saved as 4,800 billion.)
-- The biggest real surprise in the data is Zoom in early 2020, at 1.6x.
select *
from {{ ref('fct_guidance_error') }}
where actual_revenue / guided_mid not between 0.5 and 2
