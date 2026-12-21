#!/usr/bin/env python
"""Lesson 10 traffic helper: play Ostmere's billing assistant with telemetry on.

Sends the 12 synthetic billing questions in data/MAIS-300/l10_traffic.jsonl to
mistral-small-latest, five rounds by default (60 chat calls), with telemetry configured
as in MAIS-200 Lesson 10: Observing Production Traffic. Each call becomes a chat span that
the live eval from l10_live.py can select and score.

The assistant's instructions were never updated with Monday's refund policy, so it
answers from general knowledge: expect some replies the Judge labels fail.

    uv run --no-project --python 3.12 --with 'mistralai-agents>=1.2.1,<1.3' --with 'mistralai[telemetry]' \
      --with python-dotenv python l10_send_traffic.py [--rounds 5]

Run it after the first l10_live.py run: a live eval scores only spans that arrive after
it exists. Telemetry needs an Enterprise organization; sending it needs only a valid key.
"""

import argparse
import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from mistralai.client import Mistral

HERE = Path(__file__).resolve().parent
DATA = HERE.parents[3] / "data" / "MAIS-300"

load_dotenv(HERE / ".env")  # this folder's .env only, never a parent folder's

ASSISTANT_PROMPT = (
    "You are Ostmere's billing assistant. Answer refund questions in two or three "
    "sentences."
)


def load_questions():
    path = DATA / "l10_traffic.jsonl"
    return [
        json.loads(line)["question"]
        for line in path.read_text(encoding="utf-8").splitlines()
    ]


def messages_for(question):
    return [
        {"role": "system", "content": ASSISTANT_PROMPT},
        {"role": "user", "content": question},
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--rounds", type=int, default=5, help="times to send each question"
    )
    args = parser.parse_args()
    key = os.environ.get("MISTRAL_API_KEY")
    if not key:
        sys.exit("MISTRAL_API_KEY is not set: put it in app/.env (see .env.example).")

    # Imported here: it needs the SDK's telemetry extra, mistralai[telemetry].
    from mistralai.extra.observability import configure_telemetry

    client = Mistral(api_key=key)
    # As in MAIS-200 Lesson 10. On mistralai 3.12.0 each chat span records the input and
    # output messages the Judge reads (gen_ai.input.messages, gen_ai.output.messages);
    # the default redaction policy masks secrets and personal data in them.
    configure_telemetry(client)
    questions = load_questions()
    sent = 0
    for _ in range(args.rounds):
        for question in questions:
            client.chat.complete(
                model="mistral-small-latest", messages=messages_for(question)
            )
            sent += 1
    print(f"Sent {sent} billing replies with telemetry on.")
    print("Spans export when the script exits; give the live eval a few minutes.")
    print("L10_TRAFFIC PASS")


if __name__ == "__main__":
    main()
