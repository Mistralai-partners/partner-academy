#!/usr/bin/env python
"""Task 1 (SOLUTION) - Build a reliable agent with the Agents SDK.

Behavior (maps to MAIS-200 B1, FKC F1): a reliable agent needs standing behavior and
predictable, bounded turns. You give it that when you define the agent:
  - `instructions`: the standing behavior and the output contract (one short sentence).
  - `temperature=0`: no sampling randomness.
  - `max_iterations`: the most loop steps in one turn.

Grounded SDK calls (mistralai-agents>=1.2.1,<1.3 on Python 3.12+; checked against the
installed package, mistralai-agents 1.2.1 with mistralai 3.12.0):
  - agents.Agent(model=..., name=..., description=..., instructions=...,
        temperature=0, max_iterations=3)  -> an agent in this process; nothing is
        created on Mistral's servers
  - await agent.run("...")  -> a turn record: agents.Completed with .text
Source: docs.mistral.ai Agents SDK pages (Move from the Agents API, Configuring the
        agent, Agent reference), retrieved 2026-12-16.

Run from this folder:
  uv run --no-project --python 3.12 --with 'mistralai-agents>=1.2.1,<1.3' \
      --with python-dotenv python t1_reliable_agent.py
"""

import asyncio
import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from mistralai import agents

load_dotenv(Path(__file__).with_name(".env"))  # this folder's .env only, never a parent folder's
MODEL = "mistral-large-4"

# The standing behavior the agent must apply on every turn.
INSTRUCTIONS = (
    "You are a support triage assistant. Answer in one short, factual sentence. "
    "If you do not know, say you do not know."
)

# A reliable agent: standing behavior, no sampling randomness, a bounded loop.
triage = agents.Agent(
    model=MODEL,
    name="mais200-triage",
    description="Answers support questions reliably and briefly.",
    instructions=INSTRUCTIONS,
    temperature=0,
    max_iterations=3,
)


async def main():
    if not os.environ.get("MISTRAL_API_KEY"):
        raise KeyError("MISTRAL_API_KEY is not set: put it in this folder's .env")

    state = await triage.run("What does the acronym SLA stand for?")
    print(f"record={type(state).__name__}")
    print(f"instructions={triage.instructions!r}")
    print(f"temperature={triage.temperature} max_iterations={triage.max_iterations}")
    print(f"answer={state.text!r}")

    # Acceptance contract: the agent carries the standing behavior AND the safe
    # settings, and a turn completes with a real answer.
    assert triage.instructions == INSTRUCTIONS, (
        "agent has no standing behavior (instructions not set)"
    )
    assert triage.temperature == 0, "output is not deterministic (temperature != 0)"
    assert triage.max_iterations, "a turn is unbounded (max_iterations not set)"
    assert isinstance(state, agents.Completed), f"the turn did not complete: {type(state).__name__}"
    assert state.text, "agent returned an empty answer"
    print("TASK1 PASS")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except Exception as e:  # noqa: BLE001
        print(f"TASK1 FAIL: {e}")
        sys.exit(1)
