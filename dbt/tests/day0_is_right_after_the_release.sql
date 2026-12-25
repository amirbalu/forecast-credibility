-- Fails if day 0 comes before the release, or more than 5 days after it.
select accession_number, accepted_et, day0_date
from {{ ref('fct_event_returns') }}
where day0_date < accepted_et::date
   or (day0_date = accepted_et::date and accepted_et::time >= time '16:00')
   or day0_date > accepted_et::date + 5
