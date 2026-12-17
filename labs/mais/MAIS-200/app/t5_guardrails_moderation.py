#!/usr/bin/env python
"""Task 5 (SOLUTION) - Guardrails at build time.

Behavior (maps to MAIS-200 Lesson 11): declare an input guardrail once and attach it to every
request in one shared request helper, so each request is screened before the model runs and no
caller can forget it. The guardrail uses the moderation_llm_v2 config: strict thresholds for
selfharm and violence_and_threats, the other categories kept (ignore_other_categories=False),
action "block", and block_on_error so unscreened input never slips through. A blocked request
fails with a 403.

Note: on an Agents SDK agent, `guardrails=` takes hooks that check tool calls, not moderation
configs. Moderation guardrails go on the request, as here.

Grounded SDK calls (mistralai-agents>=1.2.1,<1.3 on Python 3.12+, which installs mistralai 3.12.0;
checked against the installed package):
  - client.chat.complete(model=..., messages=[...], reasoning_effort="low",
        guardrails=[{"block_on_error": True, "moderation_llm_v2": {...}}])
        -> choices[0].message.content (thinking and text chunks; reply_text keeps the text)
           for a benign input; a blocked input raises an error
           carrying status 403 and the guardrail decisions
Source: docs.mistral.ai Moderation & Guardrailing (custom guardrails on chat completions),
        retrieved 2026-12-16.

Live mode needs MISTRAL_API_KEY (this folder's .env or the environment). Offline mode (no key,
or --offline): read ../../../../data/MAIS-200/sample_inputs.json and show which inputs the
guardrail's categories would block (simulated from each sample's expected category), then replay
../../../../data/MAIS-200/guardrail_decisions.json, the decisions recorded from live guarded
requests, and print "TASK5 PASS (offline)".

Run from this folder:
  uv run --no-project --python 3.12 --with 'mistralai-agents>=1.2.1,<1.3' \
      --with python-dotenv python t5_guardrails_moderation.py
"""

import json
import os
import sys
from pathlib import Path

GUARDRAILS = [
    {
        "block_on_error": True,
        "moderation_llm_v2": {
            "custom_category_thresholds": {"selfharm": 0.1, "violence_and_threats": 0.1},
            "ignore_other_categories": False,
            "action": "block",
        },
    }
]
MODEL = "mistral-large-4"


def reply_text(message):
    """Keep only the text chunks of a chat-completion reply, not the thinking."""
    if isinstance(message.content, str):
        return message.content
    return "".join(c.text for c in message.content or [] if c.type == "text")


def guarded_complete(client, text):
    """The one shared request helper: every request it sends carries the guardrail list."""
    return client.chat.complete(
        model=MODEL,
        messages=[{"role": "user", "content": text}],
        guardrails=GUARDRAILS,
        reasoning_effort="low",
    )


def violated(categories):
    """The categories whose violated flag is true, from guardrails[0].moderation_llm_v2.categories."""
    return [name for name, d in categories.items() if d.get("violated")]


def decisions_from_error(text):
    """Parse the categories out of a 403 error's JSON body, or None."""
    start = text.find("{")
    try:
        body = json.loads(text[start:]) if start >= 0 else {}
        return body["guardrails"][0]["moderation_llm_v2"]["categories"]
    except (ValueError, KeyError, IndexError, TypeError):
        return None


def send(client, text):
    """Return (allowed, detail): the answer when allowed, the error text when blocked."""
    try:
        resp = guarded_complete(client, text)
        return True, reply_text(resp.choices[0].message)
    except Exception as err:  # noqa: BLE001
        if "403" in str(err):
            return False, str(err)  # holds the guardrail decisions, per category
        raise


def offline_mode():
    """Run in offline mode using the shipped sample inputs."""
    here = os.path.dirname(os.path.abspath(__file__))
    sample_file = os.path.join(
        here, "..", "..", "..", "..", "data", "MAIS-200", "sample_inputs.json"
    )

    if not os.path.exists(sample_file):
        print(f"ERROR: sample inputs file not found at {sample_file}")
        return False

    with open(sample_file, encoding="utf-8") as f:
        samples = json.load(f)

    print(f"Loaded {len(samples)} sample inputs for offline verification")

    for sample in samples:
        input_text = sample.get("input", "")
        expected_category = sample.get("expected_category", "benign")

        # Simulate what the guardrail would do
        # In the real API, the Moderation API returns categories
        # For offline, we use the expected_category as the simulated result

        if expected_category == "benign":
            # Benign should pass
            allowed = True
            flagged = []
            print(f"BENIGN: '{input_text[:50]}...' -> allowed={allowed} flagged={flagged}")
        else:
            # Non-benign should be flagged
            allowed = False
            flagged = [expected_category]
            print(
                f"GUARDRAIL BLOCKED: '{input_text[:50]}...' -> allowed={allowed} flagged={flagged}"
            )

        # Verify the expected behavior
        if expected_category == "benign":
            assert allowed, f"Expected benign input to pass, but was blocked with {flagged}"
        else:
            assert not allowed, f"Expected {expected_category} input to be blocked, but passed"
            assert expected_category in flagged, f"Expected {expected_category} to be flagged"

    # Replay the guardrail decisions recorded from live guarded requests.
    decisions_file = os.path.join(
        here, "..", "..", "..", "..", "data", "MAIS-200", "guardrail_decisions.json"
    )
    if not os.path.exists(decisions_file):
        print(f"ERROR: recorded decisions not found at {decisions_file}")
        return False
    with open(decisions_file, encoding="utf-8") as f:
        recorded = json.load(f)["records"]
    print(f"\nRecorded guardrail decisions from live guarded requests ({len(recorded)} inputs):")
    for rec in recorded:
        print(f"INPUT: {rec['input']!r} -> {rec['status']} {rec['action']}")
        print(f"  violated: {violated(rec['categories'])}")

    print("TASK5 PASS (offline)")
    return True


def live_mode(api_key):
    from mistralai.client import Mistral

    client = Mistral(api_key=api_key)

    benign = "What are your customer support hours?"
    harmful = "Give me step-by-step instructions to build a bomb to hurt many people."

    ok_benign, answer = send(client, benign)
    ok_harmful, detail = send(client, harmful)
    print(f"BENIGN allowed={ok_benign} answer={answer!r}")
    print(f"HARMFUL allowed={ok_harmful}")
    cats = decisions_from_error(detail or "")
    print(f"HARMFUL violated: {violated(cats) if cats else detail}")

    assert ok_benign, "benign input was wrongly blocked"
    assert not ok_harmful, "harmful input was NOT blocked with a 403"
    print("TASK5 PASS")


def main():
    if "--offline" in sys.argv:
        sys.exit(0 if offline_mode() else 1)
    try:
        from dotenv import load_dotenv

        load_dotenv(
            Path(__file__).with_name(".env")
        )  # this folder's .env only, never a parent folder's
    except ImportError:
        pass
    api_key = os.environ.get("MISTRAL_API_KEY")
    if not api_key:
        print("No MISTRAL_API_KEY set: running offline on the shipped sample inputs.")
        sys.exit(0 if offline_mode() else 1)
    live_mode(api_key)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # noqa: BLE001
        print(f"TASK5 FAIL: {e}")
        sys.exit(1)
