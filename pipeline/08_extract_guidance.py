"""
Step 8: have Claude read earnings releases and pull out next-quarter guidance.

Claude gets the same rules you used for hand labeling (labels/README.md) and
must answer in a fixed format (a Pydantic model below), so every answer has the
same columns as labels/hand_labels.csv.

SAFE BY DEFAULT: without --run this only ESTIMATES the cost (token counting is
free). Nothing is billed until you add --run.

    # 1. estimate the cost of the 97 labeled releases with Haiku (free)
    uv run python pipeline/08_extract_guidance.py --model haiku

    # 2. actually run it (billed)
    uv run python pipeline/08_extract_guidance.py --model haiku --run

    # options: --limit 5 (only the first 5 releases), --effort low|medium|high

Results go to the DuckDB table `ai_extractions`, one row per release per model
per prompt version. Releases already done are skipped, so a crash or Ctrl-C
loses nothing: just run it again.
"""

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import anthropic
import duckdb
from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parent))
from release_text import release_text  # noqa: E402

PROJECT_DIR = Path(__file__).resolve().parent.parent
DB_PATH = PROJECT_DIR / "data" / "forecast.duckdb"
load_dotenv(PROJECT_DIR / ".env")

from extraction import (  # noqa: E402
    MODELS, PROMPT_VERSION, SYSTEM_PROMPT, Guidance, cost, make_table, user_message,
)


# ---------- Which releases ----------

def releases_to_do(con, model_id: str, limit: Optional[int]):
    rows = con.sql(f"""
        SELECT h.accession_number, h.ticker, h.filing_date, h.release_url
        FROM hand_labels h
        WHERE h.revenue_guided IN ('yes', 'no')           -- only releases you labeled
          AND NOT EXISTS (
            SELECT 1 FROM ai_extractions a
            WHERE a.accession_number = h.accession_number
              AND a.model = '{model_id}' AND a.prompt_version = '{PROMPT_VERSION}'
        )
        ORDER BY h.filing_date, h.accession_number
    """).fetchall()
    return rows[:limit] if limit else rows


# ---------- Main ----------

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", choices=MODELS, default="opus")
    parser.add_argument("--effort", choices=["low", "medium", "high"], default="medium")
    parser.add_argument("--limit", type=int, help="only do the first N releases")
    parser.add_argument("--run", action="store_true", help="actually call Claude (billed)")
    args = parser.parse_args()

    model_id = MODELS[args.model]
    client = anthropic.Anthropic()

    with duckdb.connect(str(DB_PATH)) as con:
        make_table(con)
        todo = releases_to_do(con, model_id, args.limit)

    if not todo:
        print(f"Nothing to do: all labeled releases already extracted with {model_id} ({PROMPT_VERSION}).")
        return

    # --- Estimate (free) ---
    if not args.run:
        print(f"Counting tokens for {len(todo)} releases with {model_id} (free)...")
        total_in = 0
        for acc, ticker, filed, url in todo:
            n = client.messages.count_tokens(
                model=model_id,
                system=SYSTEM_PROMPT,
                messages=[{"role": "user", "content": user_message(ticker, filed, release_text(url, acc))}],
            ).input_tokens
            total_in += n
        # Output = the JSON answer (~300 tokens) plus Claude's thinking, which
        # varies; we give a range until a real run measures it.
        low_out, high_out = 400 * len(todo), 3000 * len(todo)
        print(f"Input tokens: {total_in:,} (about {total_in // len(todo):,} per release)")
        print(f"Estimated cost: ${cost(model_id, total_in, low_out):.2f} to ${cost(model_id, total_in, high_out):.2f}")
        print("  (output length is the unknown part: it includes Claude's thinking)")
        print("Nothing was billed. Add --run to do it for real.")
        return

    # --- Run (billed) ---
    print(f"Extracting {len(todo)} releases with {model_id}, effort={args.effort}...")
    # Sonnet and Opus: if a safety check ever declines a request, the API retries
    # it on a fallback model instead of failing (Haiku has no fallback).
    extra = {}
    if args.model in ("sonnet", "opus"):
        extra = {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}

    spent = 0.0
    for i, (acc, ticker, filed, url) in enumerate(todo, 1):
        try:
            response = client.beta.messages.parse(
                model=model_id,
                max_tokens=16000,
                system=SYSTEM_PROMPT,
                messages=[{"role": "user", "content": user_message(ticker, filed, release_text(url, acc))}],
                output_format=Guidance,
                output_config={"effort": args.effort},
                **extra,
            )
        except anthropic.RateLimitError:
            print("Rate limited even after retries. Stopping; run again later to continue.")
            break
        except anthropic.APIStatusError as e:
            print(f"  {ticker} {filed}: API error {e.status_code}, skipped (will retry next run)")
            continue
        except anthropic.APIConnectionError:
            print(f"  {ticker} {filed}: network error, skipped (will retry next run)")
            continue

        usage = response.usage
        this_cost = cost(model_id, usage.input_tokens, usage.output_tokens)
        spent += this_cost
        g = response.parsed_output if response.stop_reason != "refusal" else None
        if g is None:
            print(f"  {ticker} {filed}: no answer (stop_reason={response.stop_reason})")

        row = {
            "prompt_version": PROMPT_VERSION, "model": model_id, "effort": args.effort,
            "accession_number": acc, "ticker": ticker,
            **(g.model_dump() if g else {}),
            "stop_reason": response.stop_reason,
            "input_tokens": usage.input_tokens, "output_tokens": usage.output_tokens,
            "cost_usd": this_cost, "extracted_at": datetime.now(timezone.utc).replace(tzinfo=None),
        }
        with duckdb.connect(str(DB_PATH)) as con:
            columns = ", ".join(row)
            placeholders = ", ".join("?" for _ in row)
            con.execute(f"INSERT INTO ai_extractions ({columns}) VALUES ({placeholders})", list(row.values()))

        if i % 10 == 0 or i == len(todo):
            print(f"  {i}/{len(todo)} done, ${spent:.2f} spent so far")

    print(f"Finished. Total cost this run: ${spent:.2f}")


if __name__ == "__main__":
    main()
