-- The company list, minus companies that got in by mistake (see the seed file).
select
    cik,
    ticker,
    name,
    sector_group,
    -- fiscal year end arrives as text like '0131' (January 31)
    try_cast(left(fiscal_year_end, 2) as integer)  as fye_month,
    try_cast(right(fiscal_year_end, 2) as integer) as fye_day
from {{ source('raw', 'universe') }}
where ticker not in (select ticker from {{ ref('excluded_companies') }})
