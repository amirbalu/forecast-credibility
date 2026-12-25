-- Next-quarter revenue guidance Claude extracted, converted to plain dollars.
-- Growth-only guidance ("up 5%") has no dollar amount, so it is not included.
select
    a.accession_number,
    r.cik,
    c.ticker,
    c.sector_group,
    c.fye_month,
    c.fye_day,
    r.filing_date::date as guidance_date,
    a.guided_period_label,
    a.rev_low  * case a.rev_unit when 'USD billions' then 1e9 else 1e6 end as guided_low,
    a.rev_high * case a.rev_unit when 'USD billions' then 1e9 else 1e6 end as guided_high,
    a.rev_mid  * case a.rev_unit when 'USD billions' then 1e9 else 1e6 end as guided_mid,
    a.evidence
from {{ source('raw', 'ai_extractions') }} a
join {{ source('raw', 'release_primary') }} r using (accession_number)
join {{ ref('stg_companies') }} c on c.cik = r.cik
where a.model = 'claude-haiku-5-5'
  and a.prompt_version = 'v1'
  and a.revenue_guided
  and a.rev_mid is not null
  and a.rev_unit in ('USD millions', 'USD billions')
