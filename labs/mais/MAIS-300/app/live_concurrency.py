"""Live proof: client-side fan-out with one session per request.

Run: uv run --no-project --python 3.12 --with 'mistralai-agents>=1.2.1,<1.3' \
       --with python-dotenv python live_concurrency.py

Grounded (mistralai-agents>=1.2.1,<1.3; SRC-039): a session runs ONE turn at a time.
`session.run` returns `Busy` while another turn is active on THAT session, so
concurrency is supported ACROSS sessions, never inside one. Each independent
request therefore gets its own session (`await agent.start_session()` inside the
per-request coroutine), then `session.run(prompt)`, gathered behind a semaphore,
with `session.cancel()` in a finally. The retry gate around each run backs off only
on transient failures (429 / 5xx).
"""
import asyncio
import os
import time
from pathlib import Path

from dotenv import load_dotenv
from mistralai import agents

from mais.concurrency import should_retry, status_of

load_dotenv(Path(__file__).with_name(".env"))  # this folder's .env only, never a parent folder's

PROMPTS = ["Reply with just: A", "Reply with just: B", "Reply with just: C"]


async def one(agent, prompt: str, sem: asyncio.Semaphore):
    """One request on its own session, retried only on transient failures.

    A session runs one turn at a time (`Busy` otherwise), so the session is
    created here, per request, and cancelled when the request is done.
    """
    async with sem:
        session = await agent.start_session()
        try:
            for attempt in range(4):
                try:
                    return await session.run(prompt)
                except Exception as exc:
                    status = status_of(exc)
                    if attempt < 3 and status is not None and should_retry(status):
                        await asyncio.sleep(0.2 * 2**attempt)  # backoff: 0.2s, 0.4s, 0.8s
                        continue
                    raise
        finally:
            await session.cancel()


async def fan_out(agent, prompts, cap: int = 2):
    """Run independent prompts concurrently, each on its own session, at most
    `cap` in flight. Returns (elapsed seconds, results)."""
    sem = asyncio.Semaphore(cap)
    t0 = time.time()
    results = await asyncio.gather(*(one(agent, p, sem) for p in prompts))
    return time.time() - t0, results


async def main() -> None:
    agent = agents.Agent(
        model="mistral-small-latest",
        name="fanout-demo",
        instructions="Reply with just the letter you were asked for.",
    )
    seconds, results = await fan_out(agent, PROMPTS, cap=2)
    answers = [r.text.strip() for r in results]
    print(f"{len(answers)} concurrent runs in {seconds:.2f}s:", answers)
    print("should_retry(429) =", should_retry(429), "| should_retry(400) =", should_retry(400))
    assert len(answers) == 3
    print("OK")


if __name__ == "__main__":
    asyncio.run(main())
