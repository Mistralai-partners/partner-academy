"""Deterministic, offline acceptance tests for the MAIS-300 lab.

These exercise the pure logic the learner reads. They use the REAL Agents SDK
event/entry types (mistralai-agents>=1.2.1,<1.3) but make NO network calls, so
the check is reproducible and free. The live_*.py scripts prove the same code paths
against the real API.
"""

import asyncio
from types import SimpleNamespace

import pytest
from mistralai import agents
from mistralai.client.utils import RetryConfig

from mais.streaming import Fold, fold_events
from mais.concurrency import build_retry_config, should_retry, status_of
from mais.rag import chunk_text, top_k, build_grounded_prompt, vectors_scanned, context_tokens
from mais.entries import completed_entries, is_isolated_branch, pick_branch_entry, to_history
from mais.embedding_cost import bytes_per_vector, storage_ratio


# --- helpers: real SDK events/entries, no network --------------------------------
def _ev(cls, **kw):
    kw.setdefault("session_id", "s")
    kw.setdefault("turn_id", "t")
    return cls(**kw)


def _text(t):
    return _ev(agents.TextDelta, id="d", entry_id="en", text=t)


def _tool_args(json='{"q":'):
    return _ev(agents.ToolCallArgumentsDelta, id="d", entry_id="en", json=json)


def _entry_completed(entry):
    return _ev(agents.EntryCompleted, id="c", entry=entry)


def _turn_ended(state):
    return _ev(agents.TurnEnded, id="e", state=state)


def _completed(text="ok"):
    return agents.Completed(
        session_id="s", turn_id="t", cursor=None, text=text, output=[],
        stop_reason="stop", tool_calls=[],
    )


def _failed(error="upstream 503"):
    return agents.Failed(session_id="s", turn_id="t", cursor=None, text="partial", error=error)


def _tool_call(name="web_search"):
    return agents.ToolCallEntry(id="tc1", turn_id="t", tool_call_id="call1", name=name, arguments="{}")


def _message(i, role, text="hi"):
    return agents.MessageEntry(
        id=i, turn_id="t", role=role,
        content=[agents.TextContentBlock(text=text)],
    )


# --- Lesson 3: streaming fold ----------------------------------------------------
def test_stream_accumulates_all_deltas():
    events = [_text("Hel"), _text("lo "), _text("world"), _turn_ended(_completed("Hello world"))]
    r = fold_events(events)
    assert r.text == "Hello world"   # only concatenation keeps every delta
    assert r.terminated is True
    assert isinstance(r.state, agents.Completed)


def test_stream_terminates_on_failed_state():
    events = [
        _text("partial"),
        _turn_ended(_failed()),
        # a delta AFTER the terminal event must never be reached (the fold stops):
        _text("LEAKED"),
    ]
    r = fold_events(events)
    assert r.terminated is True          # a Failed turn is terminal too
    assert isinstance(r.state, agents.Failed)
    assert "LEAKED" not in r.text


def test_stream_records_tool_calls_on_entry_completed():
    events = [
        _tool_args(),  # argument fragments are skipped; the call arrives as an entry
        _entry_completed(_tool_call("web_search")),
        _text("done"),
        _turn_ended(_completed()),
    ]
    r = fold_events(events)
    assert r.tools_seen == ["web_search"]
    assert r.text == "done"


def test_fold_handler_directly():
    # the Final's replay: EntryCompleted(ToolCallEntry web_search), TextDelta, TurnEnded
    fold = Fold()
    fold.on_event(_entry_completed(_tool_call("web_search")))
    fold.on_event(_text("answer"))
    fold.on_event(_turn_ended(_completed()))
    assert fold.result.tools_seen == ["web_search"]
    assert fold.result.terminated is True
    assert fold.result.text == "answer"


# --- Lesson 4/8/9: retry policy ---------------------------------------------------
def test_should_retry_transient_only():
    assert should_retry(429) is True
    assert should_retry(503) is True
    assert should_retry(500) is True
    assert should_retry(400) is False    # 4xx never heals
    assert should_retry(401) is False
    assert should_retry(404) is False


def test_retry_config_is_exponential():
    cfg = build_retry_config()
    assert isinstance(cfg, RetryConfig)
    assert cfg.backoff.exponent > 1.0
    assert cfg.backoff.initial_interval > 0
    assert cfg.backoff.max_interval >= cfg.backoff.initial_interval


def test_status_of_reads_sdk_errors():
    class FakeStatusError(Exception):
        status_code = 429

    assert status_of(FakeStatusError()) == 429
    assert status_of(ValueError("no response")) is None


def test_fan_out_uses_one_session_per_request():
    """Regression (r10): a session runs one turn at a time (SRC-039), so the
    fan-out must create one session per request, never share one."""
    import live_concurrency

    class FakeSession:
        def __init__(self):
            self.cancelled = False

        async def run(self, prompt):
            return SimpleNamespace(text="A")

        async def cancel(self):
            self.cancelled = True

    class FakeAgent:
        def __init__(self):
            self.sessions = []

        async def start_session(self):
            s = FakeSession()
            self.sessions.append(s)
            return s

    agent = FakeAgent()
    sem = asyncio.Semaphore(2)

    async def run_all():
        return await asyncio.gather(
            *(live_concurrency.one(agent, p, sem) for p in ["p1", "p2", "p3"])
        )

    results = asyncio.run(run_all())
    assert len(agent.sessions) == 3                    # one session per request
    assert all(s.cancelled for s in agent.sessions)   # each cancelled in the finally
    assert [r.text for r in results] == ["A", "A", "A"]


# --- Lesson 2: branch entries ---------------------------------------------------------
def test_pick_branch_entry_by_occurrence():
    entries = [_message("e1", "user"), _message("e2", "assistant"),
               _message("e3", "user"), _message("e4", "assistant")]
    assert pick_branch_entry(entries, role="user", occurrence=1) == "e1"
    assert pick_branch_entry(entries, role="user", occurrence=2) == "e3"
    with pytest.raises(ValueError):
        pick_branch_entry(entries, role="user", occurrence=0)


def test_isolation_check():
    log = ["MessageEntry:e1", "MessageEntry:e2"]
    assert is_isolated_branch("s1", "s2", log, list(log)) is True
    assert is_isolated_branch("s1", "s1", log, list(log)) is False
    assert is_isolated_branch("s1", "", log, list(log)) is False
    assert is_isolated_branch("s1", "s2", log, log + ["MessageEntry:e3"]) is False


def test_to_history_shapes():
    entries = [
        _message("e1", "user", "hello"),
        _tool_call("web_search"),
        agents.ToolResultEntry(
            id="r1", turn_id="t", tool_call_id="call1", name="web_search",
            content="42 results", structured_content=None, is_error=False,
        ),
    ]
    history = to_history(entries)
    assert history[0] == {"type": "message", "role": "user",
                            "content": [{"type": "text", "text": "hello"}]}
    assert history[1] == {"type": "tool_call", "tool_call_id": "call1",
                          "name": "web_search", "arguments": "{}"}
    assert history[2]["type"] == "tool_result"
    assert history[2]["result"] == "42 results"


def test_completed_entries_reads_the_log():
    class FakeLog:
        def __init__(self, events):
            self._events = events

        async def iter_events(self):
            for e in self._events:
                yield e

    log = FakeLog([
        _ev(agents.EntryAdded, id="a", entry=_message("e1", "user")),
        _entry_completed(_message("e1", "user")),
        _entry_completed(_tool_call()),
        _turn_ended(_completed()),
    ])
    entries = asyncio.run(completed_entries(log))
    assert [e.id for e in entries] == ["e1", "tc1"]  # only EntryCompleted, in order


# --- Lesson 6: RAG chunk + cosine ---------------------------------------------------
def test_chunk_overlap():
    # 10 chars, size 4, overlap 2 -> step 2 -> windows at 0,2,4,6,8
    chunks = chunk_text("ABCDEFGHIJ", size=4, overlap=2)
    assert chunks[0] == "ABCD"
    assert chunks[1] == "CDEF"
    assert chunks[2] == "EFGH"


def test_cosine_ranks_by_direction_not_magnitude():
    query = [1.0, 0.0]
    matrix = [[0.1, 0.0], [3.0, 3.0]]
    assert top_k(query, matrix, 1) == [0]


def test_grounded_prompt_contains_context_and_query():
    p = build_grounded_prompt("What is X?", ["fact one", "fact two"])
    assert "fact one" in p and "fact two" in p
    assert "What is X?" in p


def test_flat_scan_compares_every_vector():
    assert vectors_scanned(1_200_000) == 1_200_000


def test_ivf_scan_grows_with_nprobe():
    assert vectors_scanned(1_200_000, nlist=1000, nprobe=8) == 10_600
    assert vectors_scanned(1_200_000, nlist=1000, nprobe=32) == 39_400
    with pytest.raises(ValueError):
        vectors_scanned(1_200_000, nlist=1000, nprobe=0)


def test_context_tokens_grow_with_k():
    assert context_tokens(3, 250, base_tokens=60) == 810
    assert context_tokens(10, 250, base_tokens=60) == 2_560


# --- Lesson 5: embedding storage -------------------------------------------------------
def test_bytes_per_vector():
    assert bytes_per_vector(1024, "float") == 4096
    assert bytes_per_vector(1024, "int8") == 1024
    assert bytes_per_vector(1024, "binary") == 128


def test_storage_ratio_binary_is_32x_smaller_than_float():
    assert storage_ratio(1024, "float", 1024, "binary") == pytest.approx(32.0)
