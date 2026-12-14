"""Part 2 helpers: the prompts, the supplier tool's schema, the review's answer format, and reading
a Conversations API response.

You write the calls yourself in the notebook. These are the pieces around them that don't teach
anything new.
"""

from __future__ import annotations

import json
from enum import Enum

from mistralai.extra import response_format_from_pydantic_model
from pydantic import BaseModel, Field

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
    "decide it, then say whether the contract breaks the rule. Answer only with JSON that matches "
    "the schema."
)


def lookup_prompt(contract_id: str, supplier_id: str | None) -> str:
    return f"Contract {contract_id} names supplier {supplier_id}. What is this supplier's risk tier?"


def review_prompt(contract_id: str, contract_type: str, rule_ids: list[str], markdown: str) -> str:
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
        evidence: str = Field(..., description="The contract's own words that decide this rule, quoted briefly.")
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


def parse_review(response) -> dict:
    """The review's checks, and whether the library tool ran. An unreadable answer has no checks."""
    if not hasattr(response, "outputs"):
        return {"checks": [], "library_used": False}
    try:
        data = json.loads(message_text(response))
        checks = [
            {"rule_id": str(c["rule_id"]), "deviates": bool(c["deviates"]), "evidence": str(c.get("evidence", ""))}
            for c in data.get("checks", [])
        ]
    except (json.JSONDecodeError, KeyError, TypeError, AttributeError):
        checks = []
    return {"checks": checks, "library_used": bool(entries(response, "tool.execution"))}
