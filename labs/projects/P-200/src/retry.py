"""Retry passing API errors, for every API call the notebook makes.

    response = with_backoff(client.ocr.process, model=..., document=...)   # one call
    retry_calls(client)   # from here on, client.beta.conversations and client.beta.libraries retry too
    retry.tools_sent()    # the tool names sent in tools= on each conversations.start or append, in order

A call that hits a passing error waits and tries again, with a longer pause each time (the `rate_limit`
settings in config.yaml). Passing means a rate limit (HTTP 429), a timeout (408), a server error (500,
502, 503, 504), "too early" (425), or a timeout or dropped connection before any answer came back.
Any other error, such as 400, 401, 403, 404 or 422, raises at once: trying again wouldn't change it.
Creating a library or uploading a document is retried only when the request can't have arrived (a
rate limit, or no connection), so a retry never adds a second library or a second copy of the playbook.
The wrapper also notes which tools each conversation call declared (names only), so a check cell can
tell whether a tool was really offered.
"""

from __future__ import annotations

import time

import httpx2  # the HTTP client the mistralai SDK uses: its timeout and connection errors
from mistralai.client.errors import NoResponseError

from . import config

# HTTP statuses worth another try: rate limit, timeouts, "too early" and passing server errors.
RETRY_STATUS = frozenset({408, 425, 429, 500, 502, 503, 504})
# No answer came back: a timeout, a dropped or refused connection, or no response at all.
_NO_ANSWER = (httpx2.TimeoutException, httpx2.NetworkError, httpx2.RemoteProtocolError, NoResponseError)
# The request never left this machine, so trying again can't repeat it.
_NOT_SENT = (httpx2.ConnectError, httpx2.ConnectTimeout, httpx2.PoolTimeout)
# Calls that add something: repeated only when the first try can't have arrived (see _not_sent).
_ADDS = ("libraries.create", "libraries.documents.upload")

_PLAIN = (str, bytes, int, float, bool, type(None), list, tuple, dict, set)
_RECORDED = ("start", "append")
_tools_sent: list[tuple[str, list[str]]] = []


def _tool_name(tool) -> str:
    """A tool's name from a dict or an SDK object: the function name, or the type (document_library)."""
    get = tool.get if isinstance(tool, dict) else lambda key: getattr(tool, key, None)
    function = get("function")
    if function is not None:
        name = function.get("name") if isinstance(function, dict) else getattr(function, "name", None)
        if name:
            return str(name)
    return str(get("type"))


def tools_sent() -> list[tuple[str, list[str]]]:
    """Each conversations.start or append call so far, in order: (method, names of the tools in tools=)."""
    return [(method, list(names)) for method, names in _tools_sent]


def _status(e):
    status = getattr(e, "status_code", None)
    return status if isinstance(status, int) and not isinstance(status, bool) else None


def is_transient(e: Exception) -> bool:
    """True for an error that may pass: a status in RETRY_STATUS, or no answer at all."""
    status = _status(e)
    if status is not None:
        return status in RETRY_STATUS
    return isinstance(e, _NO_ANSWER)


def _not_sent(e: Exception) -> bool:
    """True when the request can't have reached the server: a rate limit or no connection."""
    return _status(e) == 429 or isinstance(e, _NOT_SENT)


def _note(e: Exception) -> str:
    status = _status(e)
    if status == 429:
        return "rate limited"
    return f"passing API error ({f'HTTP {status}' if status is not None else type(e).__name__})"


def _retry(call, args, kwargs, retryable):
    cfg = config.load()["rate_limit"]
    for attempt in range(1, cfg["retries"] + 1):
        try:
            return call(*args, **kwargs)
        except Exception as e:
            if not retryable(e) or attempt == cfg["retries"]:
                raise
            pause = cfg["first_pause_s"] * attempt
            print(f"  {_note(e)}, retrying in {pause} s")
            time.sleep(pause)


def with_backoff(call, *args, **kwargs):
    """Run an API call, retrying a passing error with a growing pause. Other errors raise at once."""
    return _retry(call, args, kwargs, is_transient)


class _Retrying:
    """Stands in for a group of SDK calls (client.beta.conversations, ...): each call goes through with_backoff."""

    def __init__(self, group, record: bool = False, path: str = ""):
        self._group = group
        self._record = record  # note the tool names of start and append (conversations only)
        self._path = path  # such as "libraries.documents", to find the calls that add something

    def __getattr__(self, name):
        attr = getattr(self._group, name)
        if callable(attr):
            def call(*args, **kwargs):
                if self._record and name in _RECORDED:
                    _tools_sent.append((name, [_tool_name(t) for t in kwargs.get("tools") or []]))
                retryable = _not_sent if f"{self._path}.{name}" in _ADDS else is_transient
                return _retry(attr, args, kwargs, retryable)
            return call
        if name.startswith("_") or isinstance(attr, _PLAIN):
            return attr
        return _Retrying(attr, path=f"{self._path}.{name}")  # a nested group, such as libraries.documents


def retry_calls(client) -> None:
    """Make the client's conversation and library calls retry on a passing error. Safe to run twice."""
    for name in ("conversations", "libraries"):
        group = getattr(client.beta, name)
        if not isinstance(group, _Retrying):
            setattr(client.beta, name, _Retrying(group, record=name == "conversations", path=name))
