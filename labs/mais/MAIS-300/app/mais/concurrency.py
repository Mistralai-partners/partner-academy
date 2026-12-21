"""Client-side concurrency policy and retry configuration.

Grounded (mistralai-agents>=1.2.1,<1.3, which installs mistralai 3.12.0):
  - from mistralai.client.utils import RetryConfig, BackoffStrategy (unchanged in
    mistralai 3.x). RetryConfig(strategy, backoff, retry_connection_errors) is
    accepted by plain client calls as retries=<RetryConfig>, for example the batch
    polling in Lesson 8.
  - the Agents SDK fan-out is async `session.run(...)` coroutines gathered with
    asyncio.gather behind a semaphore (see live_concurrency.py). The retry loop
    around each run calls `should_retry(status_of(exc))` before backing off.

The Evaluate skill: an idempotent read like a run should retry only TRANSIENT
failures (429 + 5xx). Retrying a 4xx client error just burns quota and delays
the real error surfacing.
"""
from typing import Optional

from mistralai.client.utils import BackoffStrategy, RetryConfig


def build_retry_config() -> RetryConfig:
    """Exponential backoff: 200ms -> x2 -> capped at 5s, give up after 30s."""
    return RetryConfig(
        "backoff",
        BackoffStrategy(
            initial_interval=200,
            max_interval=5000,
            exponent=2.0,
            max_elapsed_time=30000,
        ),
        retry_connection_errors=True,
    )


def should_retry(status_code: int) -> bool:
    """Retry only transient failures: 429 (rate limit) and 5xx (server).
    Never retry 4xx client errors (bad request, auth, not found)."""
    return status_code == 429 or 500 <= status_code < 600


def status_of(exc: BaseException) -> Optional[int]:
    """The HTTP status of an SDK error, when it carries one.

    `agents.APIStatusError` exposes `.status_code`; anything else (a bug, a
    network drop with no response) returns None and is handled by the caller.
    """
    return getattr(exc, "status_code", None)
