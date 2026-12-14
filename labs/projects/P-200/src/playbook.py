"""Kesterwold's contract playbook, read from data/playbook.md.

Each rule in the playbook has a machine line that this module parses:

    `rule: PB-02 | applies_to: nda, service_agreement | clause: governing_law | severity: legal`

The model reads the same file through the Studio library. Your code uses this module to check the
model's answer: which rules exist, which apply to a contract type, and how severe a break is.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from . import config
from .models import CONTRACT_TYPES

_MACHINE_LINE = re.compile(r"^`rule:\s*(?P<body>[^`]+)`\s*$", re.MULTILINE)
SEVERITIES = ("legal", "reject")


@dataclass(frozen=True)
class Rule:
    rule_id: str
    applies_to: tuple[str, ...]
    clause: str
    severity: str


class Playbook:
    """The rules, by ID."""

    def __init__(self, rules: list[Rule]):
        self.rules = {r.rule_id: r for r in rules}

    @classmethod
    def load(cls, path: Path | None = None) -> "Playbook":
        if path is None:
            path = config.path(config.load(), "playbook")
        return cls.parse(Path(path).read_text(encoding="utf-8"))

    @classmethod
    def parse(cls, text: str) -> "Playbook":
        rules = []
        for match in _MACHINE_LINE.finditer(text):
            fields = {}
            for part in ("rule: " + match["body"]).split("|"):
                key, _, value = part.partition(":")
                fields[key.strip()] = value.strip()
            applies = tuple(t.strip() for t in fields["applies_to"].split(","))
            unknown = [t for t in applies if t not in CONTRACT_TYPES]
            if unknown or fields["severity"] not in SEVERITIES:
                raise ValueError(f"playbook rule {fields['rule']} has an unknown type or severity")
            rules.append(Rule(fields["rule"], applies, fields["clause"], fields["severity"]))
        if not rules:
            raise ValueError("no rules found in the playbook")
        return cls(rules)

    def exists(self, rule_id: str) -> bool:
        return rule_id in self.rules

    def applicable(self, contract_type: str) -> list[str]:
        """The IDs of the rules that apply to a contract type, sorted."""
        return sorted(r.rule_id for r in self.rules.values() if contract_type in r.applies_to)

    def severity(self, rule_id: str) -> str:
        """'legal' or 'reject'. Raises KeyError for a rule the playbook doesn't have."""
        return self.rules[rule_id].severity
