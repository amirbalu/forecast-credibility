"""Find the exact time each earnings release reached the SEC.

Why it matters: the stock market closes at 4:00pm Eastern. News at 7am moves that
day's price; news at 4:20pm moves the NEXT day's. The filing date alone can't tell.

Reads the SEC files already saved in data/raw/submissions, so nothing new is downloaded.
Builds table release_times.   Run:  uv run python pipeline/12_release_times.py
"""
import gzip
import json

import duckdb
import pandas as pd

from sec_client import DB_PATH, RAW_DIR

rows = []
for path in sorted((RAW_DIR / "submissions").glob("CIK*")):
    text = gzip.decompress(path.read_bytes()).decode() if path.suffix == ".gz" else path.read_text()
    data = json.loads(text)
    filings = data["filings"]["recent"] if "filings" in data else data   # main file vs older pages
    rows += zip(filings["accessionNumber"], filings["acceptanceDateTime"])

times = pd.DataFrame(rows, columns=["accession_number", "accepted"]).drop_duplicates("accession_number")
# The SEC gives UTC ("Z"). Convert to New York time, which handles daylight saving for us.
times["accepted_et"] = pd.to_datetime(times["accepted"], utc=True, format="ISO8601").dt.tz_convert("America/New_York").dt.tz_localize(None)

con = duckdb.connect(str(DB_PATH))
con.execute("""
    create or replace table release_times as
    select r.cik, r.accession_number, r.filing_date::date as filing_date, t.accepted_et::timestamp as accepted_et
    from release_primary r left join times t using (accession_number)
""")
print(con.sql("""
    select count(*) as releases, count(accepted_et) as with_time,
           round(100 * avg((accepted_et::time <  time '09:30')::int), 1) as pct_before_open,
           round(100 * avg((accepted_et::time between time '09:30' and time '15:59:59')::int), 1) as pct_during,
           round(100 * avg((accepted_et::time >= time '16:00')::int), 1) as pct_after_close,
           sum((abs(date_diff('day', accepted_et::date, filing_date)) > 4)::int) as date_disagrees
    from release_times
""").df().to_string(index=False))
