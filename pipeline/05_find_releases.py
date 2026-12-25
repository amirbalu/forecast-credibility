"""
05_find_releases.py: find the press release inside every earnings 8-K.

An 8-K filing is a bundle of files. Companies report quarterly results in an 8-K with
Item 2.02 ("Results of Operations and Financial Condition") and attach the press
release as Exhibit 99.1. File names vary by company (NVIDIA: q3fy27pr.htm), so we read
each filing's header, which lists every document's official TYPE (8-K, EX-99.1, EX-99.2, ...).

Creates table: release_docs, one row per document of type EX-99.x in an earnings 8-K
    (cik, accession_number, filing_date, doc_type, filename, description, url)

Run with:  uv run python pipeline/05_find_releases.py      (~9,300 requests, ~25 minutes first time)
"""

import html
import re

import duckdb
import pandas as pd
from bs4 import BeautifulSoup

from sec_client import DB_PATH, get_text

con = duckdb.connect(str(DB_PATH))
earnings_8ks = con.execute("""
    SELECT f.cik, f.accession_number, f.filing_date
    FROM filings f
    JOIN universe u ON u.cik = f.cik
    WHERE f.form = '8-K'
      AND f.items LIKE '%2.02%'
      AND f.filing_date >= '2015-01-01'
    ORDER BY f.filing_date, f.cik
""").fetchall()
con.close()
print(f"Earnings 8-Ks to scan: {len(earnings_8ks):,}")


def documents_in(header_html: str):
    """Yield (type, filename, description) for each document listed in a filing header."""
    text = html.unescape(header_html)
    for block in text.split("<DOCUMENT>")[1:]:
        def field(name):
            m = re.search(rf"<{name}>([^\n<]*)", block)
            return m.group(1).strip() if m else None
        yield field("TYPE"), field("FILENAME"), field("DESCRIPTION")


def documents_in_index_page(index_html: str):
    """Fallback: yield (type, filename, description) from the filing's regular index page table."""
    soup = BeautifulSoup(index_html, "lxml")
    for tr in soup.select("table.tableFile tr")[1:]:
        cells = [td.get_text(strip=True) for td in tr.find_all("td")]
        if len(cells) >= 4:
            yield cells[3], cells[2], cells[1]          # Type, Document, Description


def list_documents(folder: str, accession: str):
    """Try the header file first; if the SEC server fails on it, use the index page instead."""
    try:
        header = get_text(f"{folder}/{accession}-index-headers.html",
                          save_as=f"releases/headers/{accession}.html.gz")
        if header:
            return list(documents_in(header))
    except RuntimeError:
        pass                                             # e.g. persistent 504 Gateway Time-out
    try:
        page = get_text(f"{folder}/{accession}-index.htm", save_as=f"releases/index_pages/{accession}.html.gz")
        if page:
            return list(documents_in_index_page(page))
    except RuntimeError:
        pass
    return None


rows, failed = [], []
for i, (cik, accession, filing_date) in enumerate(earnings_8ks, start=1):
    folder = f"https://www.sec.gov/Archives/edgar/data/{cik}/{accession.replace('-', '')}"
    documents = list_documents(folder, accession)
    if documents is None:
        failed.append({"cik": cik, "accession_number": accession, "filing_date": filing_date})
        continue
    for doc_type, filename, description in documents:
        if doc_type and doc_type.upper().startswith("EX-99") and filename:
            rows.append({
                "cik": cik, "accession_number": accession, "filing_date": filing_date,
                "doc_type": doc_type.upper(), "filename": filename, "description": description,
                "url": f"{folder}/{filename}",
            })
    if i % 500 == 0 or i == len(earnings_8ks):
        print(f"  scanned {i:,} / {len(earnings_8ks):,}", flush=True)

docs = pd.DataFrame(rows)
con = duckdb.connect(str(DB_PATH))
con.execute("CREATE OR REPLACE TABLE release_docs AS SELECT * FROM docs")
summary = con.execute("""
    SELECT COUNT(DISTINCT accession_number)                                         AS filings_with_ex99,
           COUNT(DISTINCT CASE WHEN doc_type = 'EX-99.1' THEN accession_number END) AS filings_with_ex99_1
    FROM release_docs
""").df()
print(summary.to_string(index=False))
failed = pd.DataFrame(failed, columns=["cik", "accession_number", "filing_date"])
con.execute("CREATE OR REPLACE TABLE release_scan_failures AS SELECT * FROM failed")
print(f"Filings that could not be read (kept in release_scan_failures): {len(failed)}")
con.close()
