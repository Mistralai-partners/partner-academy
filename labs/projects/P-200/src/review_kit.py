"""Part 2 helpers: the prompts, the supplier tool's schema, the review's answer format, reading
a Conversations API response, and the given fail-closed wrappers and evidence gate.

You write the calls yourself in the notebook. These are the pieces around them that don't teach
anything new. The operational wrappers (`tier_or_unknown`, `review_or_incomplete`) and
`evidence_is_verbatim` are given scaffolding: the batch uses them so a failure fails closed, while
the raw calls stay in the diagnostic check cells, where their errors remain visible.
"""

from __future__ import annotations

import json
from enum import Enum

from mistralai.extra import response_format_from_pydantic_model
from pydantic import BaseModel, Field

from .models import SUPPLIER_TIERS

LOOKUP_INSTRUCTIONS = (
    "You help Kesterwold's legal team check suppliers. Use the lookup_supplier tool to find a "
    "supplier's risk tier, then answer with the tier in one word."
)

LOOKUP_TOOL = {
    "type": "function",
    "function": {
        "name": "lookup_supplier",
        "description": "Look up a supplier's risk tier in Kesterwold's supplier register.",
        "parameters": {
            "type": "object",
            "properties": {
                "supplier_id": {
                    "type": "string",
                    "description": "The supplier ID printed on the contract, such as SUP-11.",
                }
            },
            "required": ["supplier_id"],
        },
    },
}

REVIEW_INSTRUCTIONS = (
    "You review supplier contracts for the legal team of Kesterwold Group against Kesterwold's "
    "contract playbook. Search the library for every rule you are asked to check before you decide. "
    "Read each rule exactly as it is written. For each rule, quote the contract's own words that "
    "decide it as an exact contiguous quote, with no ellipses and no paraphrase, then say whether "
    "the contract breaks the rule. Answer only with JSON that matches the schema."
)


def lookup_prompt(contract_id: str, supplier_id: str | None) -> str:
    return f"Contract {contract_id} names supplier {supplier_id}. What is this supplier's risk tier?"


def review_prompt(contract_id: str, contract_type: str, rule_ids: list[str], markdown: str) -> str:
    if not isinstance(markdown, str):
        raise TypeError(f"markdown must be the contract's text as a string, not {type(markdown).__name__}")
    return (
        f"Contract {contract_id} is a {contract_type.replace('_', ' ')}. "
        f"Check it against these playbook rules: {', '.join(rule_ids)}. "
        "Give exactly one check per rule.\n\n"
        f"The contract:\n\n{markdown}"
    )


def review_format(rule_ids: list[str]):
    """The review's answer format: one check per rule, and the rule ID can only be one of rule_ids."""
    RuleId = Enum("RuleId", {r.replace("-", "_"): r for r in rule_ids}, type=str)

    class RuleCheck(BaseModel):
        rule_id: RuleId = Field(..., description="The playbook rule this check is about.")
        evidence: str = Field(..., description="The contract's own words that decide this rule: an exact contiguous quote from the contract text, with no ellipses.")
        deviates: bool = Field(..., description="True if the contract breaks this rule.")

    class ContractReview(BaseModel):
        checks: list[RuleCheck] = Field(..., description="One check for every rule listed in the request.")

    return response_format_from_pydantic_model(ContractReview)


def entries(response, kind: str) -> list:
    """The output entries of one type from a Conversations API response, such as 'function.call'."""
    return [e for e in response.outputs if getattr(e, "type", "") == kind]


def message_text(response) -> str:
    """The text of the last message the model returned."""
    messages = entries(response, "message.output")
    if not messages:
        return ""
    content = messages[-1].content
    if isinstance(content, str):
        return content
    return "".join(getattr(chunk, "text", "") or "" for chunk in content or [])


def _normalize_ws(text: str) -> str:
    return " ".join(text.split())


def evidence_is_verbatim(evidence, markdown) -> bool:
    """True when `evidence` is a nonempty, non-ellipsis, exact contiguous quote from `markdown`.

    Both arguments must be strings (a non-string Markdown is rejected before prompting, in
    `review_prompt`). Only whitespace is normalized. Verbatim presence proves the quote is in the
    source, not legal sufficiency or entailment: a human review remains necessary.
    """
    if not isinstance(evidence, str) or not isinstance(markdown, str):
        return False
    quote = _normalize_ws(evidence)
    if not quote or "..." in quote or "…" in quote:
        return False
    return quote in _normalize_ws(markdown)


def tier_or_unknown(call) -> str:
    """Operational fail-closed wrapper: run `call()` and return its tier when it is a known outcome.

    An exception, a missing value or any other value gives "unknown". Keep the raw call in the
    diagnostic check cells, where its errors stay visible.
    """
    try:
        tier = call()
    except Exception:
        return "unknown"
    return tier if tier in SUPPLIER_TIERS else "unknown"


def review_or_incomplete(call, retries: int = 2) -> dict:
    """Operational fail-closed wrapper: run `call()` and return its review, or a failed review
    (library not used) with a safe error code when it can't get a grounded one.

    Two kinds of answer are asked for again, from one shared budget of `retries` more attempts
    (3 attempts in all by default, whichever mix of the two happens):
    - no readable checks (no output, or text that doesn't parse);
    - readable checks, but the `document_library` tool didn't run (`library_used` not True).
    A call that raises has already had its retries in `retry.py`, so it isn't repeated here.
    The error codes, from the last attempt: "review_call_failed" (the call raised),
    "review_unreadable" (still no readable checks) and "library_not_used" (the last answer was
    readable but ungrounded: it comes back with its checks and `library_used` False, so
    `check_review` still rejects it). Never the exception's text.
    """
    attempts = retries + 1
    for attempt in range(1, attempts + 1):
        try:
            review = call()
        except Exception:
            return {"checks": [], "library_used": False, "error": "review_call_failed"}
        if isinstance(review, dict) and isinstance(review.get("checks"), list) and review["checks"]:
            review.setdefault("library_used", False)
            if review["library_used"] is True:
                return review
            if attempt == attempts:
                return {**review, "error": "library_not_used"}
            print(f"  review didn't search the library, asking again ({attempt + 1} of {attempts})")
            continue
        if attempt < attempts:
            print(f"  review unreadable, asking again ({attempt + 1} of {attempts})")
    return {"checks": [], "library_used": False, "error": "review_unreadable"}


def parse_review(response) -> dict:
    """The review's checks with their raw field types, and whether the library tool ran.

    An unreadable answer has no checks. `library_used` counts only a `document_library` execution,
    not any arbitrary tool execution.
    """
    if not hasattr(response, "outputs"):
        return {"checks": [], "library_used": False}
    try:
        data = json.loads(message_text(response))
        checks = [
            {"rule_id": c["rule_id"], "deviates": c.get("deviates"), "evidence": c.get("evidence", "")}
            if isinstance(c, dict) and "rule_id" in c
            else {"rule_id": None, "deviates": None, "evidence": None, "malformed": True}
            # malformed entries are preserved with an explicit invalid-shape flag, so the
            # parse_review() -> check_review() path rejects them instead of dropping them silently
            for c in data.get("checks", [])
        ]
    except (json.JSONDecodeError, KeyError, TypeError, AttributeError):
        checks = []
    library_used = any(
        getattr(e, "name", "") == "document_library" for e in entries(response, "tool.execution")
    )
    return {"checks": checks, "library_used": library_used}
