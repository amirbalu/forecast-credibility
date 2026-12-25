"""
Step 10: extract guidance from EVERY earnings release, with the Batch API.

Same model (Claude Haiku 5.5) and exactly the same prompt (v1, in
extraction.py) that scored 99% against the hand labels in steps 8-9.

The Batch API runs requests in the background at HALF price; results usually
arrive within an hour (24 hours at most). Four commands, run in order:

    uv run python pipeline/10_extract_all.py download   # get release texts from the SEC (free, ~20 min)
    uv run python pipeline/10_extract_all.py estimate   # count tokens -> cost (free)
    uv run python pipeline/10_extract_all.py submit     # send the batches (BILLED; asks to confirm)
    uv run python pipeline/10_extract_all.py collect    # save results to DuckDB (run until all done)

Every step can be re-run safely: downloads are cached, releases that already
have results are never sent again, and collected batches are not re-read.
"""

import argparse
import json
import random
import sys
from datetime import datetime, timezone
from pathlib import Path

import anthropic
import duckdb
from anthropic.types.message_create_params import MessageCreateParamsNonStreaming
from anthropic.types.messages.batch_create_params import Request
from dotenv import load_dotenv
from pydantic import ValidationError

sys.path.insert(0, str(Path(__file__).resolve().parent))
from extraction import (  # noqa: E402
    PROMPT_VERSION, SYSTEM_PROMPT, Guidance, cost, make_table, user_message,
)
from release_text import release_text  # noqa: E402

PROJECT_DIR = Path(__file__).resolve().parent.parent
DB_PATH = PROJECT_DIR / "data" / "forecast.duckdb"
load_dotenv(PROJECT_DIR / ".env")

MODEL = "claude-haiku-5-5"
EFFORT = "medium"           # same setting as the 99% test
BATCH_DISCOUNT = 0.5        # Batch API = 50% of normal prices
REQUESTS_PER_BATCH = 1500   # keeps each batch well under the 256 MB limit


def all_releases(con):
    """Every primary earnings release (one per 8-K), with the company's ticker."""
    return con.sql("""
        SELECT r.accession_number, u.ticker, r.filing_date::DATE AS filing_date, r.url
        FROM release_primary r
        JOIN universe u USING (cik)
        ORDER BY r.filing_date, r.accession_number
    """).fetchall()


def not_yet_extracted(con):
    done = {a for (a,) in con.execute(
        "SELECT accession_number FROM ai_extractions WHERE model = ? AND prompt_version = ?",
        [MODEL, PROMPT_VERSION]).fetchall()}
    pending = {a for (a,) in con.execute(
        "SELECT accession_number FROM extraction_batch_items i JOIN extraction_batches b USING (batch_id) "
        "WHERE NOT b.collected").fetchall()}
    return [r for r in all_releases(con) if r[0] not in done and r[0] not in pending]


def make_batch_tables(con):
    con.execute("""
        CREATE TABLE IF NOT EXISTS extraction_batches (
            batch_id VARCHAR PRIMARY KEY, model VARCHAR, prompt_version VARCHAR,
            n_requests INTEGER, submitted_at TIMESTAMP, collected BOOLEAN
        )""")
    con.execute("""
        CREATE TABLE IF NOT EXISTS extraction_batch_items (
            batch_id VARCHAR, accession_number VARCHAR, ticker VARCHAR
        )""")
    con.execute("""
        CREATE TABLE IF NOT EXISTS release_text_failures (
            accession_number VARCHAR, url VARCHAR, error VARCHAR
        )""")


# ---------- download ----------

def cmd_download(args):
    with duckdb.connect(str(DB_PATH)) as con:
        make_table(con)
        make_batch_tables(con)
        releases = all_releases(con)
    print(f"{len(releases):,} releases; downloading any not yet cached (8 per second)...")
    failures = []
    for i, (acc, ticker, filed, url) in enumerate(releases, 1):
        try:
            release_text(url, acc)
        except Exception as e:  # a few SEC documents may be missing or broken
            failures.append((acc, url, f"{type(e).__name__}: {e}"[:300]))
        if i % 500 == 0:
            print(f"  {i:,}/{len(releases):,}  ({len(failures)} failed)", flush=True)
    with duckdb.connect(str(DB_PATH)) as con:
        con.execute("DELETE FROM release_text_failures")
        if failures:
            con.executemany("INSERT INTO release_text_failures VALUES (?, ?, ?)", failures)
    print(f"Done. {len(releases) - len(failures):,} texts ready, {len(failures)} failed "
          f"(listed in table release_text_failures).")


# ---------- estimate ----------

def cmd_estimate(args):
    client = anthropic.Anthropic()
    with duckdb.connect(str(DB_PATH)) as con:
        make_table(con)
        make_batch_tables(con)
        todo = not_yet_extracted(con)
        failed = {a for (a,) in con.execute("SELECT accession_number FROM release_text_failures").fetchall()}
        # Measured output per release from the 96-release test run.
        avg_out = con.execute(
            "SELECT avg(output_tokens) FROM ai_extractions WHERE model = ? AND prompt_version = ?",
            [MODEL, PROMPT_VERSION]).fetchone()[0] or 500
    todo = [r for r in todo if r[0] not in failed]
    if not todo:
        print("Nothing left to extract.")
        return

    # Count tokens exactly (free) on a random sample, measure tokens per
    # character, and scale up by the character count of every release.
    random.seed(42)
    sample = random.sample(todo, min(args.sample, len(todo)))
    sample_tokens = sample_chars = 0
    for acc, ticker, filed, url in sample:
        msg = user_message(ticker, filed, release_text(url, acc))
        sample_tokens += client.messages.count_tokens(
            model=MODEL, system=SYSTEM_PROMPT, messages=[{"role": "user", "content": msg}]).input_tokens
        sample_chars += len(msg)
    tokens_per_char = sample_tokens / sample_chars
    total_chars = sum(len(user_message(t, f, release_text(u, a))) for a, t, f, u in todo)
    total_in = int(total_chars * tokens_per_char)
    total_out = int(avg_out * len(todo))

    full_price = cost(MODEL, total_in, total_out)
    print(f"Releases to extract: {len(todo):,}")
    print(f"Input tokens:  ~{total_in:,} (exact count on {len(sample)} random releases, scaled by length)")
    print(f"Output tokens: ~{total_out:,} ({avg_out:.0f} per release, measured in the test run)")
    print(f"Cost at normal price: ${full_price:.2f}")
    print(f"Cost with Batch API (50% off): ${full_price * BATCH_DISCOUNT:.2f}")
    print("Nothing was billed.")


# ---------- submit ----------

def make_request(acc, ticker, filed, url):
    return Request(
        custom_id=acc,  # the accession number links each answer back to its release
        params=MessageCreateParamsNonStreaming(
            model=MODEL,
            max_tokens=16000,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user_message(ticker, filed, release_text(url, acc))}],
            output_config={
                "effort": EFFORT,
                "format": {"type": "json_schema", "schema": anthropic.transform_schema(Guidance)},
            },
        ),
    )


def cmd_submit(args):
    client = anthropic.Anthropic()
    with duckdb.connect(str(DB_PATH)) as con:
        make_table(con)
        make_batch_tables(con)
        failed = {a for (a,) in con.execute("SELECT accession_number FROM release_text_failures").fetchall()}
        todo = [r for r in not_yet_extracted(con) if r[0] not in failed]
    if args.limit:
        todo = todo[:args.limit]
    if not todo:
        print("Nothing left to submit.")
        return

    n_batches = -(-len(todo) // REQUESTS_PER_BATCH)
    print(f"About to submit {len(todo):,} releases to {MODEL} in {n_batches} batch(es). THIS IS BILLED.")
    print("Run 'estimate' first if you haven't seen the cost.")
    if not args.yes and input("Type yes to continue: ").strip().lower() != "yes":
        print("Cancelled. Nothing was sent.")
        return

    for start in range(0, len(todo), REQUESTS_PER_BATCH):
        chunk = todo[start:start + REQUESTS_PER_BATCH]
        batch = client.messages.batches.create(requests=[make_request(*r) for r in chunk])
        with duckdb.connect(str(DB_PATH)) as con:
            con.execute("INSERT INTO extraction_batches VALUES (?, ?, ?, ?, ?, false)",
                        [batch.id, MODEL, PROMPT_VERSION, len(chunk), datetime.now(timezone.utc).replace(tzinfo=None)])
            con.executemany("INSERT INTO extraction_batch_items VALUES (?, ?, ?)",
                            [(batch.id, acc, ticker) for acc, ticker, _, _ in chunk])
        print(f"  submitted batch {batch.id} with {len(chunk):,} releases")
    print("All submitted. Results usually take under an hour; run 'collect' to check.")


# ---------- collect ----------

def cmd_collect(args):
    client = anthropic.Anthropic()
    with duckdb.connect(str(DB_PATH)) as con:
        make_table(con)
        make_batch_tables(con)
        batches = con.execute(
            "SELECT batch_id, n_requests FROM extraction_batches WHERE NOT collected ORDER BY submitted_at").fetchall()
    if not batches:
        print("No batches waiting to be collected.")
        return

    total_cost = 0.0
    for batch_id, n in batches:
        batch = client.messages.batches.retrieve(batch_id)
        c = batch.request_counts
        if batch.processing_status != "ended":
            print(f"{batch_id}: still running ({c.succeeded + c.errored} of {n} finished)")
            continue

        with duckdb.connect(str(DB_PATH)) as con:
            tickers = dict(con.execute(
                "SELECT accession_number, ticker FROM extraction_batch_items WHERE batch_id = ?", [batch_id]).fetchall())

        rows, problems = [], 0
        for result in client.messages.batches.results(batch_id):
            acc = result.custom_id
            if result.result.type != "succeeded":
                problems += 1  # errored / expired / canceled: not saved, so the next 'submit' resends it
                continue
            msg = result.result.message
            fields = {}
            if msg.stop_reason != "refusal":
                text = next((b.text for b in msg.content if b.type == "text"), "")
                try:
                    fields = Guidance.model_validate_json(text).model_dump()
                except ValidationError:
                    problems += 1
                    continue
            this_cost = cost(MODEL, msg.usage.input_tokens, msg.usage.output_tokens) * BATCH_DISCOUNT
            total_cost += this_cost
            rows.append({
                "prompt_version": PROMPT_VERSION, "model": MODEL, "effort": EFFORT,
                "accession_number": acc, "ticker": tickers.get(acc),
                **fields,
                "stop_reason": msg.stop_reason,
                "input_tokens": msg.usage.input_tokens, "output_tokens": msg.usage.output_tokens,
                "cost_usd": this_cost, "extracted_at": datetime.now(timezone.utc).replace(tzinfo=None),
            })

        with duckdb.connect(str(DB_PATH)) as con:
            for row in rows:
                cols = ", ".join(row)
                con.execute(f"INSERT INTO ai_extractions ({cols}) VALUES ({', '.join('?' for _ in row)})",
                            list(row.values()))
            con.execute("UPDATE extraction_batches SET collected = true WHERE batch_id = ?", [batch_id])
        print(f"{batch_id}: saved {len(rows):,} results, {problems} problem(s) (will be resent by the next 'submit')")

    if total_cost:
        print(f"Cost of the results collected now: ${total_cost:.2f}")


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("download")
    p = sub.add_parser("estimate")
    p.add_argument("--sample", type=int, default=200, help="releases to count tokens on exactly")
    p = sub.add_parser("submit")
    p.add_argument("--yes", action="store_true", help="skip the confirmation question")
    p.add_argument("--limit", type=int, help="only submit the first N releases (for a small trial)")
    sub.add_parser("collect")
    args = parser.parse_args()
    {"download": cmd_download, "estimate": cmd_estimate, "submit": cmd_submit, "collect": cmd_collect}[args.command](args)


if __name__ == "__main__":
    main()
