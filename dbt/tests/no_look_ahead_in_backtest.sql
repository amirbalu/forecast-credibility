-- Fails if any score uses information that wasn't public before the release.
select accession_number, newest_info_used, accepted_et
from {{ ref('fct_backtest_events') }}
where newest_info_used >= accepted_et::date
   or accepted_et::date <= date '2020-12-31'
