"""Live proof: run one turn with the on_event fold and print what arrived.

Run: uv run --no-project --python 3.12 --with 'mistralai-agents>=1.2.1,<1.3' \
       --with python-dotenv python live_stream.py

Grounded (mistralai-agents>=1.2.1,<1.3): session.run(..., on_event=handler) calls
the handler with each agents.Event of the turn while the call waits; TurnEnded is
terminal in every state (Completed / Interrupted / Failed).
"""
import asyncio
import os
from pathlib import Path

from dotenv import load_dotenv
from mistralai import agents

from mais.streaming import Fold

load_dotenv(Path(__file__).with_name(".env"))  # this folder's .env only, never a parent folder's


async def main() -> None:
    agent = agents.Agent(
        model="mistral-small-latest",
        name="stream-fold-demo",
        instructions="Answer in one short sentence.",
    )
    session = await agent.start_session()
    fold = Fold()
    seen_types = []

    def tap(event: agents.Event) -> None:
        seen_types.append(type(event).__name__)
        fold.on_event(event)

    await session.run(
        "In one short sentence, what is retrieval-augmented generation?",
        on_event=tap,
    )
    print("event types seen:", sorted(set(seen_types)))
    print(f"terminated: {fold.result.terminated} | state: {type(fold.result.state).__name__}")
    print("final text:", fold.result.text[:200])
    assert fold.result.terminated, "turn never terminated"
    assert fold.result.text, "no text accumulated"
    print("OK")


if __name__ == "__main__":
    asyncio.run(main())
