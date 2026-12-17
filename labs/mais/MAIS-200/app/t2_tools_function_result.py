#!/usr/bin/env python
"""Task 2 (SOLUTION) - Give the model a tool and return its result, then a subagent.

Behavior (maps to MAIS-200 B1, FKC F2, F3, F16):
  Part 1 (Lesson 2), the raw round trip on Chat Completions function calling: when the
  model needs data it cannot know, its reply carries a tool call. Your code runs the
  function and sends the result back in a `role: "tool"` message whose `tool_call_id`
  MATCHES the call's `id`. Chat Completions keeps no state, so the second request resends
  the whole message list.
  Part 2 (Lesson 2), the same loop with the Agents SDK: the `@agents.tool` function goes in
  the agent's `tools`, and the harness runs the round trip for you.
  Part 3 (Lesson 3), sessions and a subagent: two turns on one session, and a refund
  specialist declared on the orchestrator with `subagents=[agents.Subagent(...)]`. The
  specialist has the order lookup in its own `tools`, so it checks the order before it
  answers, and its instructions hold the refund rule it applies. The orchestrator passes it
  the order id and the customer's full question. The subagent reports back; the orchestrator
  writes the answer, and the last check confirms the answer follows the rule.

Grounded SDK calls (mistralai-agents>=1.2.1,<1.3 on Python 3.12+; checked against the
installed package, mistralai-agents 1.2.1 with mistralai 3.12.0):
  - client.chat.complete(model=..., messages=[...], tools=[...], reasoning_effort="low")
        -> choices[0].message.tool_calls[0]: .id, .function.name, .function.arguments
        -> choices[0].message.content: a list of chunks, type "thinking" then type "text"
           (Mistral Large 4 always reasons; "low" is its least reasoning)
  - {"role": "tool", "name": ..., "content": <str>, "tool_call_id": <the call's id>}
  - @agents.tool on a typed, documented function; agents.Agent(tools=[...]); await agent.run(...)
  - agents.Subagent(name=..., description=..., instructions=..., tools=[...])
  - await agent.start_session(); await session.run(...); await session.subagents();
    await session.cancel()
Source: docs.mistral.ai Function calling (Chat Completions), Move from the Agents API,
        Tools, Sessions and Subagents, retrieved 2026-12-16; Reasoning, retrieved 2026-12-17.

Live only: needs MISTRAL_API_KEY in this folder's .env or the environment. Run from this folder:
  uv run --no-project --python 3.12 --with 'mistralai-agents>=1.2.1,<1.3' \
      --with python-dotenv python t2_tools_function_result.py
"""

import asyncio
import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from mistralai import agents
from mistralai.client import Mistral

load_dotenv(Path(__file__).with_name(".env"))  # this folder's .env only, never a parent folder's
MODEL = "mistral-large-4"

# The "external system" the model cannot see directly.
ORDERS = {"A-100": "shipped", "A-200": "processing"}

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "get_order_status",
            "description": "Return the status of an order given its id.",
            "parameters": {
                "type": "object",
                "properties": {"order_id": {"type": "string", "description": "The order id."}},
                "required": ["order_id"],
            },
        },
    }
]


@agents.tool
def get_order_status(order_id: str) -> str:
    """Return the status of an order given its id."""
    return json.dumps({"order_id": order_id, "status": ORDERS.get(order_id, "unknown")})


# ---------------------------------------------------------------- part 1: the raw round trip
def reply_text(message):
    """Keep only the text chunks of a chat-completion reply, not the thinking."""
    if isinstance(message.content, str):
        return message.content
    return "".join(c.text for c in message.content or [] if c.type == "text")


def resolve(client):
    """Ask, run the tool the model calls, send the result back, return the FINAL message."""
    messages = [
        {
            "role": "system",
            "content": "Use get_order_status to answer, then state the status plainly.",
        },
        {"role": "user", "content": "What is the status of order A-100?"},
    ]
    resp = client.chat.complete(
        model=MODEL, messages=messages, tools=TOOLS, temperature=0, reasoning_effort="low"
    )
    msg = resp.choices[0].message
    if not msg.tool_calls:
        return msg  # the model answered without the tool; main() asserts on this

    # Run the real function and return the result with the MATCHING tool_call_id.
    call = msg.tool_calls[0]
    result = get_order_status(**json.loads(call.function.arguments))
    messages.append(msg)
    messages.append(
        {"role": "tool", "name": call.function.name, "content": result, "tool_call_id": call.id}
    )
    final = client.chat.complete(
        model=MODEL, messages=messages, tools=TOOLS, temperature=0, reasoning_effort="low"
    )
    return final.choices[0].message


# ---------------------------------------------------------------- part 2: the same loop, SDK
orders_agent = agents.Agent(
    model=MODEL,
    name="mais200-orders",
    instructions="Use get_order_status to answer, then state the status plainly.",
    tools=[get_order_status],
    temperature=0,
    max_iterations=4,
)


async def resolve_with_sdk():
    """The harness calls get_order_status and sends its result back for you."""
    return await orders_agent.run("What is the status of order A-100?")


async def main():
    client = Mistral(api_key=os.environ["MISTRAL_API_KEY"])
    out = resolve(client)
    state = await resolve_with_sdk()
    print(f"final_tool_calls={len(out.tool_calls or [])}")
    print(f"answer={reply_text(out)!r}")
    print(f"sdk_record={type(state).__name__}")
    print(f"sdk_answer={state.text!r}")

    # Acceptance contract: both loops closed - the model got its tool result and produced
    # a final answer that reflects the real status ("shipped").
    assert not out.tool_calls, (
        "the round trip never finished (the reply is still a tool call); "
        "the tool result was not returned with a matching tool_call_id"
    )
    content = reply_text(out).lower()
    assert "shipped" in content, f"final answer does not reflect the tool result: {content!r}"
    assert isinstance(state, agents.Completed), (
        f"the SDK turn did not complete: {type(state).__name__}"
    )
    sdk_text = (state.text or "").lower()
    assert "shipped" in sdk_text, f"SDK answer does not reflect the tool result: {sdk_text!r}"
    print("TASK2 PASS")

    await subagent_main()


# ---------------------------------------------------------------- part 3: subagent section (Lesson 3)
refund_specialist = agents.Subagent(
    name="refund-specialist",
    description="Answers refund questions: eligibility, timing and how to request one.",
    instructions=(
        "You handle refund questions only. Check the order with get_order_status first. "
        "Refund rule: an order whose status is processing has not shipped, so it is eligible: "
        "it can be cancelled for a full refund. A shipped order follows the return policy. "
        "Answer in one short sentence that says whether the order is eligible and why."
    ),
    tools=[get_order_status],
    builtins=agents.Builtins(subagents=False),
)

orchestrator = agents.Agent(
    model=MODEL,
    name="mais200-orchestrator",
    description="Routes support questions to the right specialist.",
    instructions=(
        "Answer general support questions yourself in one short sentence. "
        "For refund questions, ask the refund-specialist subagent. In your task, give it "
        "the order id and the customer's full question, word for word. "
        "Wait for its result, then answer in one short sentence."
    ),
    temperature=0,
    max_iterations=8,
    subagents=[refund_specialist],
)


async def routed_session():
    """One general turn, then a refund follow-up on the same session."""
    session = await orchestrator.start_session()
    first = await session.run("My order is A-200. What does SLA stand for?")
    second = await session.run("Can I get a refund on that order?")
    started = await session.subagents()
    await session.cancel()
    return session, first, second, started


async def subagent_main():
    session, first, second, started = await routed_session()
    same = first.session_id == second.session_id == session.id
    print(
        f"session={session.id}"
        + (" (same id on both turns)" if same else " (NEW id on the follow-up)")
    )
    print(f"routed_answer={second.text!r}")
    print(f"subagents_started={len(started)}")

    assert first.session_id == second.session_id == session.id, "the follow-up ran in a new session"
    assert isinstance(second, agents.Completed), (
        f"the routed turn did not complete: {type(second).__name__}"
    )
    assert started, "the refund question never reached a subagent"
    answer = (second.text or "").lower()
    follows_rule = any(w in answer for w in ("full refund", "cancel", "eligible"))
    denies = any(w in answer for w in ("cannot", "can't", "can’t", "not eligible", "no refund"))
    assert follows_rule and not denies, f"the answer breaks the refund rule: {answer!r}"
    print("TASK2 SUBAGENT PASS")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except Exception as e:  # noqa: BLE001
        print(f"TASK2 FAIL: {e}")
        sys.exit(1)
