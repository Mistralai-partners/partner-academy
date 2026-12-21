"""Live proof: branch a session from an earlier entry of its own history.

Run: uv run --no-project --python 3.12 --with 'mistralai-agents>=1.2.1,<1.3' \
       --with python-dotenv python live_restart.py

Grounded (mistralai-agents>=1.2.1,<1.3): start_session runs turns and the history
is the event log (EntryCompleted entries with stable ids), readable after cancel();
start_session(history=...) seeds a NEW local session, leaving the original untouched.
"""
import asyncio
import os
from pathlib import Path

from dotenv import load_dotenv
from mistralai import agents

from mais.entries import (
    completed_entries,
    is_isolated_branch,
    pick_branch_entry,
    to_history,
)

load_dotenv(Path(__file__).with_name(".env"))  # this folder's .env only, never a parent folder's


def log_of(entries) -> list:
    """A comparable snapshot of a session's log: entry type and id, in order."""
    return [f"{type(e).__name__}:{e.id}" for e in entries]


async def main() -> None:
    agent = agents.Agent(
        model="mistral-small-latest",
        name="branch-demo",
        instructions="Answer in one word when asked for one word.",
    )
    session = await agent.start_session()
    await session.run("My favorite color is blue. Please acknowledge in one word.")
    await session.run("Actually change it: my favorite color is now green. Acknowledge.")

    # A live session's iter_events() follows the session until it ends, so cancel
    # first; the cancelled session's history stays readable.
    await session.cancel()
    entries = await completed_entries(session)
    log_before = log_of(entries)

    # Branch from the FIRST user entry (before the color was changed to green).
    branch_point = pick_branch_entry(entries, role="user", occurrence=1)
    kept = entries[: [e.id for e in entries].index(branch_point) + 1]
    branch = await agent.start_session(history=to_history(kept))
    answer = await branch.run("What is my favorite color? Answer with one word.")

    entries_after = await completed_entries(session)
    log_after = log_of(entries_after)

    print(f"original session: {session.id}")
    print(f"branching from entry:  {branch_point}")
    print(f"branched session: {branch.id}  (different from the original)")
    print("original log unchanged:", list(log_before) == list(log_after))
    isolated = is_isolated_branch(session.id, branch.id, log_before, log_after)
    assert isolated, "branch was not a new, isolated session"
    assert answer, "branched session produced no answer"
    print("OK")


if __name__ == "__main__":
    asyncio.run(main())
