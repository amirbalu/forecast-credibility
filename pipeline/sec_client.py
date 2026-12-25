"""
sec_client.py: a small, polite helper for downloading data from SEC EDGAR.

Every script in this project downloads through get_json(), which:
  1. sends your name + email (from .env) as the User-Agent, which the SEC requires
  2. waits between requests so we stay under the SEC's 10-requests-per-second limit
  3. saves each download under data/raw/ so re-running a script reads from disk
  4. retries a few times if the SEC answers "too many requests" or has a hiccup

SEC rules: https://www.sec.gov/os/accessing-edgar-data
"""

import gzip
import json
import os
import time
from pathlib import Path

import requests
from dotenv import load_dotenv

# --- Folders -----------------------------------------------------------------
PROJECT_DIR = Path(__file__).resolve().parent.parent   # the forecast-credibility folder
DATA_DIR = PROJECT_DIR / "data"
RAW_DIR = DATA_DIR / "raw"
DB_PATH = DATA_DIR / "forecast.duckdb"

# --- Who we are (read from .env, never written in the code) --------------------
load_dotenv(PROJECT_DIR / ".env")
USER_AGENT = os.getenv("SEC_USER_AGENT", "").strip()
if not USER_AGENT or "example.com" in USER_AGENT:
    raise SystemExit("Put your name and email in .env as SEC_USER_AGENT first (see .env.example).")

_session = requests.Session()
_session.headers.update({"User-Agent": USER_AGENT, "Accept-Encoding": "gzip, deflate"})

# --- Speed limit ---------------------------------------------------------------
SECONDS_BETWEEN_REQUESTS = 0.125   # = 8 requests per second (SEC max is 10)
_last_request_time = 0.0


def _wait_your_turn():
    global _last_request_time
    wait = SECONDS_BETWEEN_REQUESTS - (time.time() - _last_request_time)
    if wait > 0:
        time.sleep(wait)
    _last_request_time = time.time()


def get_json(url: str, save_as: str, refresh: bool = False):
    """Download JSON from `url`, saving it to data/raw/<save_as>.

    If that file already exists (and refresh is False), read it from disk instead.
    If save_as ends in ".gz", the file is stored compressed (much smaller on disk).
    Returns the parsed JSON, or None if the SEC says the page doesn't exist (404).
    """
    path = RAW_DIR / save_as
    compressed = save_as.endswith(".gz")
    if path.exists() and not refresh:
        text = gzip.decompress(path.read_bytes()).decode() if compressed else path.read_text()
        return json.loads(text)

    for attempt in range(1, 6):
        _wait_your_turn()
        response = _session.get(url, timeout=60)
        if response.status_code == 200:
            path.parent.mkdir(parents=True, exist_ok=True)
            if compressed:
                path.write_bytes(gzip.compress(response.content))
            else:
                path.write_text(response.text)
            return response.json()
        if response.status_code == 404:
            return None
        if response.status_code in (429, 500, 502, 503, 504):
            time.sleep(2 ** attempt)   # back off: 2s, 4s, 8s, ...
            continue
        response.raise_for_status()
    raise RuntimeError(f"Gave up after 5 tries: {url}")


def get_text(url: str, save_as: str, refresh: bool = False):
    """Like get_json, but for web pages/text files (e.g. an 8-K press release).

    Returns the text, or None if the page doesn't exist (404). ".gz" names are stored compressed.
    """
    path = RAW_DIR / save_as
    compressed = save_as.endswith(".gz")
    if path.exists() and not refresh:
        return gzip.decompress(path.read_bytes()).decode() if compressed else path.read_text()

    for attempt in range(1, 6):
        _wait_your_turn()
        response = _session.get(url, timeout=60)
        if response.status_code == 200:
            path.parent.mkdir(parents=True, exist_ok=True)
            text = response.text
            if compressed:
                path.write_bytes(gzip.compress(text.encode()))
            else:
                path.write_text(text)
            return text
        if response.status_code == 404:
            return None
        if response.status_code in (429, 500, 502, 503, 504):
            time.sleep(2 ** attempt)
            continue
        response.raise_for_status()
    raise RuntimeError(f"Gave up after 5 tries: {url}")
