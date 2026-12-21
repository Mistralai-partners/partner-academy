"""Fold an Agents SDK turn event stream into a terminal final state.

Grounded (mistralai-agents>=1.2.1,<1.3, which installs mistralai 3.12.0):
`session.run(..., on_event=handler)` calls `handler` with each `agents.Event` of
the turn while the call waits:

  - `TurnStarted` opens the turn. `TurnEnded` closes it and is TERMINAL in every
    state: its `state` is the turn's final record, `Completed`, `Interrupted` or
    `Failed`.
  - `TextDelta` carries the new text of the message the model is writing.
    Accumulate it.
  - `ToolCallArgumentsDelta` carries new raw JSON of a tool call's arguments while
    the model writes them. The final call arrives as an entry, so the fold skips it.
  - `EntryAdded` then `EntryCompleted` carry each history entry: a `MessageEntry`,
    a `ToolCallEntry` or a `ToolResultEntry`. `EntryCompleted` has the whole, final entry.
  - `SessionUpdated` carries the session's status change.

The Evaluate skill: a client must ACCUMULATE text deltas and TERMINATE on the one
terminal event, `TurnEnded`, whatever its `state`. Forgetting the `Failed` state is
the classic "the UI hangs on a failed turn" production bug.
"""
from dataclasses import dataclass, field
from typing import Iterable, List, Optional

from mistralai import agents


@dataclass
class StreamResult:
    text: str = ""
    tools_seen: List[str] = field(default_factory=list)
    terminated: bool = False
    state: Optional[object] = None


class Fold:
    """`on_event` handler: accumulate deltas, record tool calls, terminate on `TurnEnded`."""

    def __init__(self) -> None:
        self.result = StreamResult()

    def on_event(self, event: agents.Event) -> None:
        if isinstance(event, agents.TextDelta):
            self.result.text += event.text
        elif isinstance(event, agents.ToolCallArgumentsDelta):
            pass  # argument fragments; the final call arrives as an entry
        elif isinstance(event, agents.EntryCompleted):
            if isinstance(event.entry, agents.ToolCallEntry):
                self.result.tools_seen.append(event.entry.name)
        elif isinstance(event, agents.TurnEnded):
            self.result.terminated = True
            self.result.state = event.state


def fold_events(events: Iterable[agents.Event]) -> StreamResult:
    """Run a Fold over an iterable of SDK events and return its StreamResult.

    Stops at the terminal event: nothing after `TurnEnded` is processed, so a
    failed turn can never leak later deltas into the text.
    """
    fold = Fold()
    for event in events:
        fold.on_event(event)
        if fold.result.terminated:
            break
    return fold.result
