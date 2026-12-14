"""Retry on rate limits (HTTP 429), for every API call the notebook makes.

    response = with_backoff(client.ocr.process, model=..., document=...)   # one call
    retry_calls(client)   # from here on, client.beta.conversations and client.beta.libraries retry too
    retry.tools_sent()    # the tool names sent in tools= on each conversations.start or append, in order

A call that hits a rate limit waits and tries again, with a longer pause each time (the `rate_limit`
settings in config.yaml). Any other error raises at once. The wrapper also notes which tools each
conversation call declared (names only), so a check cell can tell whether a tool was really offered.
"""

from __future__ import annotations

import time

from . import config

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


def with_backoff(call, *args, **kwargs):
    """Run an API call, retrying on HTTP 429 with a growing pause. Other errors raise at once."""
    cfg = config.load()["rate_limit"]
    for attempt in range(1, cfg["retries"] + 1):
        try:
            return call(*args, **kwargs)
        except Exception as e:
            if getattr(e, "status_code", None) != 429 or attempt == cfg["retries"]:
                raise
            pause = cfg["first_pause_s"] * attempt
            print(f"  rate limited, retrying in {pause} s")
            time.sleep(pause)


class _Retrying:
    """Stands in for a group of SDK calls (client.beta.conversations, ...): each call goes through with_backoff."""

    def __init__(self, group, record: bool = False):
        self._group = group
        self._record = record  # note the tool names of start and append (conversations only)

    def __getattr__(self, name):
        attr = getattr(self._group, name)
        if callable(attr):
            def call(*args, **kwargs):
                if self._record and name in _RECORDED:
                    _tools_sent.append((name, [_tool_name(t) for t in kwargs.get("tools") or []]))
                return with_backoff(attr, *args, **kwargs)
            return call
        if name.startswith("_") or isinstance(attr, _PLAIN):
            return attr
        return _Retrying(attr)  # a nested group, such as libraries.documents


def retry_calls(client) -> None:
    """Make the client's conversation and library calls retry on HTTP 429. Safe to run twice."""
    for name in ("conversations", "libraries"):
        group = getattr(client.beta, name)
        if not isinstance(group, _Retrying):
            setattr(client.beta, name, _Retrying(group, record=name == "conversations"))
