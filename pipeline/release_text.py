"""
Helper: download an earnings press release and turn it into plain text.

The HTML is saved (gzipped) under data/raw/releases/text/ so each release is
downloaded from the SEC only once. Tables are kept readable: each table row
becomes one line with its cells separated by " | ", because guidance is
sometimes given in a table instead of a sentence.

The cleaned text is cached too (data/raw/releases/clean_v1/), because parsing
9,000+ HTML files takes about 15 minutes. If you ever change the cleaning
below, rename the folder (clean_v2) so old and new text never mix.
"""

import gzip
import re

from bs4 import BeautifulSoup

from sec_client import RAW_DIR, get_text

CLEAN_DIR = RAW_DIR / "releases" / "clean_v1"


def release_text(url: str, accession_number: str) -> str:
    cached = CLEAN_DIR / f"{accession_number}.txt.gz"
    if cached.exists():
        return gzip.decompress(cached.read_bytes()).decode("utf-8")
    text = _clean(url, accession_number)
    CLEAN_DIR.mkdir(parents=True, exist_ok=True)
    cached.write_bytes(gzip.compress(text.encode("utf-8")))
    return text


def _clean(url: str, accession_number: str) -> str:
    html = get_text(url, f"releases/text/{accession_number}.html.gz")
    if html is None:
        raise FileNotFoundError(f"SEC has no document at {url}")
    soup = BeautifulSoup(html, "lxml")

    for tag in soup(["script", "style"]):
        tag.decompose()

    # Turn each table row into a single "cell | cell | cell" line.
    for row in soup.find_all("tr"):
        cells = [c.get_text(" ", strip=True) for c in row.find_all(["td", "th"])]
        cells = [c for c in cells if c]
        row.replace_with(soup.new_string("\n" + " | ".join(cells) + "\n"))

    # Line breaks only after block elements (paragraphs, divs, ...), so a
    # sentence split across <span> or <font> tags stays on one line.
    for br in soup.find_all("br"):
        br.replace_with("\n")
    for block in soup.find_all(["p", "div", "li", "h1", "h2", "h3", "h4", "h5", "h6", "table"]):
        block.append("\n")

    text = soup.get_text()
    text = text.replace("\xa0", " ")
    text = re.sub(r"[ \t]+", " ", text)          # runs of spaces -> one space
    text = re.sub(r" *\n *", "\n", text)          # trim around line breaks
    text = re.sub(r"\n{3,}", "\n\n", text)        # at most one blank line
    return text.strip()
