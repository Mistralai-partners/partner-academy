"""Branch a session from an earlier entry of its own history (safe branching).

Grounded (mistralai-agents>=1.2.1,<1.3, which installs mistralai 3.12.0):
  - a session's history is its event log: every finished entry arrives as an
    `EntryCompleted` event carrying a `MessageEntry`, a `ToolCallEntry` or a
    `ToolResultEntry`, each with a stable `id`. Read a finished turn's entries with
    `turn.iter_events()`; for a whole live session, cancel it first with
    `await session.cancel()`, then `session.iter_events()`: the log stays readable.
  - `await agent.start_session(history=...)` seeds a NEW local session with
    history-import entries (dicts of the `HistoryImportEntry` shape, types
    `message`, `tool_call`, `tool_result`). Only a local session takes `history=`.
    A deployed agent's stored session is continued with `agent.session(session_id)`.

The Evaluate skill: pick the correct branch point (the Nth entry of a given role),
seed the new session with the entries up to it, and verify isolation: the branch is
a genuinely new session and the original log reads exactly as before.
"""
from typing import Any, List

from mistralai import agents


async def completed_entries(log_owner) -> list:
    """The finished entries of a turn (or of a cancelled session), in order.

    `EntryCompleted` carries the whole, final entry; `EntryAdded` before it may be
    partial. A live session's `iter_events()` follows the session until it ends,
    so cancel the session first; a cancelled session's history stays readable.
    """
    entries = []
    async for event in log_owner.iter_events():
        if isinstance(event, agents.EntryCompleted):
            entries.append(event.entry)
    return entries


def pick_branch_entry(entries: List[Any], role: str = "user", occurrence: int = 1) -> str:
    """Return the id of the `occurrence`-th (1-based) entry with the given role."""
    if occurrence < 1:
        raise ValueError("occurrence is 1-based")
    seen = 0
    for e in entries:
        if getattr(e, "role", None) == role:
            seen += 1
            if seen == occurrence:
                return e.id
    raise ValueError(f"no entry #{occurrence} with role={role!r}")


def to_history(entries: List[Any]) -> list:
    """Session entries, as history-import dicts for `start_session(history=...)`.

    `MessageEntry` -> {"type": "message", "role", "content": [text chunks]};
    `ToolCallEntry` -> {"type": "tool_call", "tool_call_id", "name", "arguments"};
    `ToolResultEntry` -> {"type": "tool_result", "tool_call_id", "result"}, or an
    `error` field instead of `result` when the call failed. Keep each `tool_call`
    and its `tool_result` paired by `tool_call_id` when you slice.
    """
    history = []
    for e in entries:
        if isinstance(e, agents.MessageEntry):
            text = "".join(
                c.text for c in e.content if getattr(c, "type", "") == "text"
            )
            history.append(
                {
                    "type": "message",
                    "role": e.role,
                    "content": [{"type": "text", "text": text}],
                }
            )
        elif isinstance(e, agents.ToolCallEntry):
            history.append(
                {
                    "type": "tool_call",
                    "tool_call_id": e.tool_call_id,
                    "name": e.name,
                    "arguments": e.arguments,
                }
            )
        elif isinstance(e, agents.ToolResultEntry):
            if getattr(e, "is_error", False):
                history.append(
                    {
                        "type": "tool_result",
                        "tool_call_id": e.tool_call_id,
                        "error": {"message": str(getattr(e, "content", ""))},
                    }
                )
            else:
                history.append(
                    {
                        "type": "tool_result",
                        "tool_call_id": e.tool_call_id,
                        "result": getattr(e, "content", None),
                    }
                )
    return history


def is_isolated_branch(original_id, branch_id, original_log_before, original_log_after) -> bool:
    """A branch is safe only if it created a NEW session and left the original log unchanged."""
    return (
        bool(branch_id)
        and branch_id != original_id
        and list(original_log_before) == list(original_log_after)
    )
