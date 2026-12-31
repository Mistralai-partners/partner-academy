"""The closed values the project works with, and the records Parts 2 and 3 pass around."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

CONTRACT_TYPES = ("nda", "service_agreement", "data_processing_agreement")

CLAUSE_KINDS = (
    "confidentiality",
    "term",
    "governing_law",
    "liability",
    "payment",
    "data_location",
    "breach_notification",
    "sub_processors",
)

# What the supplier lookup can end with. "unknown" means no usable tier came back: the model never
# called the tool, the call or the handler raised, or the result was missing, malformed or not a
# known tier. "not_found" is different: the lookup completed and the register doesn't know the
# supplier. A missing or any other value is invalid: normalize it to "unknown", never approve.
SUPPLIER_TIERS = ("low", "medium", "high", "not_found", "denied", "unknown")

_TRACE_ID = re.compile(r"[0-9a-f]{32}")  # used with fullmatch: no trailing-newline acceptance

ROUTES = ("approve", "legal", "reject")

RULE_IDS = tuple(f"PB-{n:02d}" for n in range(1, 8))
REASONS = RULE_IDS + ("INCOMPLETE", "SUPPLIER_RISK", "UNKNOWN_SUPPLIER", "NONE")


@dataclass(frozen=True)
class Review:
    """One contract's review, as Part 2 saved it in out/review/<contract_id>.json."""

    contract_id: str
    contract_type: str
    flagged: list[str]
    complete: bool
    trace_id: str | None
    trace_readable: bool = False

    @property
    def has_valid_trace_id(self) -> bool:
        """True when the trace ID is 32 lowercase hex characters."""
        return isinstance(self.trace_id, str) and _TRACE_ID.fullmatch(self.trace_id) is not None

    @classmethod
    def load(cls, path: Path) -> "Review":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls(
            contract_id=data["contract_id"],
            contract_type=data["contract_type"],
            flagged=sorted(data["flagged"]),
            complete=data.get("review_complete") is True,
            trace_id=data.get("trace_id"),
            trace_readable=data.get("trace_readable") is True,
        )


def load_review(path: Path) -> tuple[Review, str | None]:
    """A saved review and the supplier tier the lookup returned for it (None if the field is missing)."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return Review.load(path), data.get("supplier_tier")


@dataclass(frozen=True)
class Route:
    """Where a contract goes, and the one reason that decided it."""

    route: str  # one of ROUTES
    reason: str  # one of REASONS
