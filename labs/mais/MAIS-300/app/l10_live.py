#!/usr/bin/env python
"""Lesson 10, steps 4 and 5: score live billing replies with a live eval, then decide.

Needs an Enterprise organization, the Workspace Admin or Observability Viewer role and a
user API key (service account keys can't create live evals), and the Judge that
l10_validate.py created (its slug is in l10_resources.json).

    uv run --no-project --python 3.12 --with 'mistralai-agents>=1.2.1,<1.3' --with python-dotenv python l10_live.py

First run: creates the live eval. It scores only spans that arrive after it exists, so
the first read finds nothing. Then run l10_send_traffic.py, wait a few minutes, and run
this script again to read the results.

    python l10_live.py --clean-up   delete the live eval and the Dataset this lab created
                                    (Judges have no delete endpoint)
"""

import argparse
import json
import os
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

from dotenv import load_dotenv
from mistralai.client import Mistral

HERE = Path(__file__).resolve().parent
STATE = HERE / "l10_resources.json"  # written by l10_validate.py

load_dotenv(HERE / ".env")  # this folder's .env only, never a parent folder's
client = Mistral(api_key=os.environ.get("MISTRAL_API_KEY") or "not-set")

FILTER = (
    'gen_ai.operation.name = "chat" AND gen_ai.request.model = "mistral-small-latest"'
)
SAMPLING = {"type": "probabilistic", "percentage": 20}


# Step 4: go live with a live eval (mistralai 3.12.0)
def go_live(judge_slug):
    live = client.beta.observability.evaluations.create_pipeline(
        name="Billing replies: refund policy",
        selectors=[{"source_kind": "span", "filter": FILTER}],
        definitions=[
            {
                "slug": judge_slug,
                "mapping": {"question": "input_messages", "reply": "output_messages"},
                "sampling": SAMPLING,
            }
        ],
    )
    cfg = live.pipeline_configs[0]
    print("Live eval:", cfg.slug, "runs Judge version", cfg.scorer_version)
    return live, cfg


# Step 5: read the results and decide (mistralai 3.12.0)
def read_results(cfg_slug):
    now = datetime.now(timezone.utc)
    res = client.beta.observability.spans.search_span_evaluations(
        from_=now - timedelta(hours=24),
        to=now,
        page_size=100,
        search_expression=f"evaluation_name = 'judge:{cfg_slug}'",
    )
    return res.span_evaluations.results or []


def decide(rows):
    counts = Counter(r.score_label for r in rows)
    fail_share = counts["fail"] / max(len(rows), 1)
    print(dict(counts), f"fail share {fail_share:.0%}")
    for r in rows:
        if r.score_label == "fail":
            print(r.trace_id, r.explanation)  # open it in the Trace Explorer
    return fail_share


def load_state():
    return json.loads(STATE.read_text()) if STATE.exists() else {}


def save_state(state):
    STATE.write_text(json.dumps(state, indent=2) + "\n")


def existing_live_eval(state):
    """Reuse the live eval an earlier run created (names are unique per workspace)."""
    if not state.get("pipeline_id"):
        return None
    live = client.beta.observability.evaluations.get_pipeline(
        pipeline_id=state["pipeline_id"]
    )
    cfg = live.pipeline_configs[0]
    print("Live eval (reused):", cfg.slug, "runs Judge version", cfg.scorer_version)
    return live, cfg


def clean_up(state):
    if state.get("pipeline_id"):
        client.beta.observability.evaluations.delete_pipeline(
            pipeline_id=state.pop("pipeline_id")
        )
        state.pop("config_slug", None)
        print("Deleted the live eval.")
    if state.get("dataset_id"):
        client.beta.observability.datasets.delete(dataset_id=state.pop("dataset_id"))
        print("Deleted the Dataset.")
    save_state(state)
    print(
        f"Kept the Judge {state.get('judge_slug', '')}: Judges have no delete endpoint."
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--clean-up", action="store_true", help="delete the live eval and the Dataset"
    )
    args = parser.parse_args()
    if not os.environ.get("MISTRAL_API_KEY"):
        sys.exit("MISTRAL_API_KEY is not set: put it in app/.env (see .env.example).")
    state = load_state()
    if args.clean_up:
        return clean_up(state)
    if not state.get("judge_slug"):
        sys.exit("No Judge yet: run l10_validate.py (without --local) first.")

    found = existing_live_eval(state)
    if found is None:
        live, cfg = go_live(state["judge_slug"])
        state.update(pipeline_id=live.id, config_slug=cfg.slug)
        save_state(state)
    else:
        live, cfg = found

    rows = read_results(cfg.slug)
    print(f"Scored spans in the last 24 hours: {len(rows)}")
    if not rows:
        print("No results yet: run l10_send_traffic.py, wait a few minutes, run again.")
        return
    decide(rows)
    print("L10_LIVE PASS")


if __name__ == "__main__":
    main()
