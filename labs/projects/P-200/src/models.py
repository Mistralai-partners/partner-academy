"""The closed values the project works with, and the records Parts 2 and 3 pass around."""

from __future__ import annotations

import json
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

# What the supplier lookup can end with. "unknown" means the model never called the tool.
SUPPLIER_TIERS = ("low", "medium", "high", "not_found", "denied", "unknown")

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

    @classmethod
    def load(cls, path: Path) -> "Review":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls(
            contract_id=data["contract_id"],
            contract_type=data["contract_type"],
            flagged=sorted(data["flagged"]),
            complete=bool(data["review_complete"]),
            trace_id=data.get("trace_id"),
        )


def load_review(path: Path) -> tuple[Review, str]:
    """A saved review and the supplier tier the lookup returned for it."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return Review.load(path), data["supplier_tier"]


@dataclass(frozen=True)
class Route:
    """Where a contract goes, and the one reason that decided it."""

    route: str  # one of ROUTES
    reason: str  # one of REASONS
