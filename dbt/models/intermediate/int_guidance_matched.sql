-- Each piece of guidance next to the quarter it was about, plus a reason if it
-- can't be used. Nothing is silently deleted: unusable rows stay here, labeled.
with next_quarter as (
    -- The guided quarter is the first one that ends after the guidance date.
    select
        g.*,
        q.period_end,
        q.revenue    as actual_revenue,
        q.filed_date as actual_filed_date,
        q.source     as actual_source,
        date_diff('day', g.guidance_date, q.period_end) as days_to_quarter_end
    from {{ ref('stg_revenue_guidance') }} g
    left join {{ ref('int_quarterly_revenue') }} q
      on q.cik = g.cik and q.period_end > g.guidance_date
    qualify row_number() over (partition by g.accession_number order by q.period_end) = 1
),

with_fiscal_quarter as (
    -- Which fiscal quarter is that? Count back from the fiscal year end in
    -- steps of ~91 days. Used to double-check the label Claude wrote.
    select
        *,
        4 - (round(
            ((make_date(2001, fye_month, least(fye_day, 28))
              - make_date(2001, month(period_end)::int, least(day(period_end)::int, 28)) + 365) % 365) / 91.25
        )::int % 4) as fiscal_quarter,
        try_cast(regexp_extract(guided_period_label, 'Q([1-4])', 1) as integer) as label_quarter
    from next_quarter
),

checked as (
    select
        *,
        case
            when period_end is null or days_to_quarter_end > 100
                then 'no_actual_yet'
            when label_quarter is distinct from fiscal_quarter
                then 'quarter_mismatch'      -- e.g. pre-announcing a quarter that already ended
            when regexp_matches(evidence, '(subscription|product|adjusted) revenue', 'i')
                 and not regexp_matches(evidence, 'total (net )?revenue', 'i')
                then 'partial_revenue'       -- guided only a piece of revenue
            when accession_number in (select accession_number from {{ ref('excluded_guidance') }})
                then 'manual_review'         -- not comparable; reason is in the seed file
            when regexp_extract(evidence, '(non-? ?gaap )?(net |total |operating )*(revenue|sales)', 1, 'i') <> ''
                 and not regexp_matches(evidence, 'gaap and non-? ?gaap|u\.s\. gaap|[|:] ?gaap \|', 'i')
                then 'non_gaap_revenue'      -- our actuals are GAAP, so not comparable
            when date_diff('day', period_end, actual_filed_date) > 150
                then 'late_actual'           -- filed so late it may already be restated
            when actual_revenue <= 0
                 or actual_revenue / guided_mid not between 0.05 and 20
                then 'scale_error'           -- thousands/millions/billions mix-up
        end as problem
    from with_fiscal_quarter
)

select
    *,
    case
        when problem is not null then problem
        -- Several usable releases for one quarter: keep the first (original) guidance.
        when row_number() over (
            partition by cik, period_end, (problem is null)
            order by guidance_date, accession_number
        ) > 1 then 'later_update'
    end as exclusion_reason
from checked
