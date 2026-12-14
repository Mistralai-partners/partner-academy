"""Checkpoint codes: a short code that sums up what your build produced at the end of each part.

    checkpoint.write(1, records)   # end of Part 1
    checkpoint.write(2, records)   # end of Part 2
    checkpoint.write(3, records)   # end of Part 3 (also reads out/audit.jsonl)

Each call keeps only the checkpoint's fields from your records (closed values: IDs from the data,
values from fixed lists, booleans and whole numbers), sorts them, writes the manifest to
out/checkpoint-<n>.json, and prints a 7-character code. The code is made the same way every time:
the manifest as canonical JSON, prefixed with the project salt from config.yaml, hashed with SHA-256,
and the first 7 characters of the hash in lowercase base32.

The same build on the same data gives the same code. You enter the codes in the Final Project Check.
Nothing here knows the right answers: a code only tells you what your build did.
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
from pathlib import Path

from . import config
from .models import CLAUSE_KINDS, CONTRACT_TYPES, REASONS, ROUTES, RULE_IDS, SUPPLIER_TIERS

_CONTRACT_ID = re.compile(r"^CT-\d{3}$")
_TRACE_ID = re.compile(r"^[0-9a-f]{32}$")


def _contract_id(v):
    if not isinstance(v, str) or not _CONTRACT_ID.match(v):
        raise ValueError(f"contract_id {v!r} is not a contract ID such as CT-101")
    return v


def _one_of(allowed):
    def check(v):
        if v not in allowed:
            raise ValueError(f"{v!r} is not one of {', '.join(allowed)}")
        return v

    return check


def _sorted_subset(allowed):
    def check(v):
        if not isinstance(v, (list, tuple)) or any(x not in allowed for x in v):
            raise ValueError(f"{v!r} must be a list of values from {', '.join(allowed)}")
        return sorted(set(v))

    return check


def _boolean(v):
    if not isinstance(v, bool):
        raise ValueError(f"{v!r} must be True or False")
    return v


def _count(v):
    if isinstance(v, bool) or not isinstance(v, int) or v < 0:
        raise ValueError(f"{v!r} must be a whole number, 0 or more")
    return v


FIELDS = {
    1: {
        "contract_id": _contract_id,
        "contract_type": _one_of(CONTRACT_TYPES),
        "clauses": _sorted_subset(CLAUSE_KINDS),
        "page_count": _count,
    },
    2: {
        "contract_id": _contract_id,
        "flagged": _sorted_subset(RULE_IDS),
        "review_complete": _boolean,
        "supplier_tier": _one_of(SUPPLIER_TIERS),
        "cra_spans": _count,
    },
    3: {
        "contract_id": _contract_id,
        "route": _one_of(ROUTES),
        "reason": _one_of(REASONS),
    },
}


def manifest(n: int, records: list[dict], audit_path: Path | None = None) -> dict:
    """The checkpoint's manifest: its fields only, normalised and sorted."""
    if n not in FIELDS:
        raise ValueError("checkpoint must be 1, 2 or 3")
    rows = []
    for i, record in enumerate(records):
        row = {}
        for field, check in FIELDS[n].items():
            if field not in record:
                raise ValueError(f"record {i} has no '{field}' field (checkpoint {n} needs {', '.join(FIELDS[n])})")
            try:
                row[field] = check(record[field])
            except ValueError as e:
                raise ValueError(f"record {i}, field '{field}': {e}") from None
        rows.append(row)
    ids = [r["contract_id"] for r in rows]
    if len(ids) != len(set(ids)):
        raise ValueError("two records have the same contract_id: keep one record per contract")
    result = {"checkpoint": n, "records": sorted(rows, key=lambda r: r["contract_id"])}
    if n == 3:
        result["audited"] = audited(ids, audit_path)
    return result


def audited(contract_ids: list[str], audit_path: Path | None = None) -> int:
    """How many of these contracts have a complete record in out/audit.jsonl.

    Complete means: the contract ID, a route and a reason from the allowed lists, and the review's
    trace ID as 32 lowercase hex characters.
    """
    path = audit_path or config.out_dir(config.load()) / "audit.jsonl"
    if not Path(path).exists():
        return 0
    complete = set()
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue
        if (
            isinstance(rec, dict)
            and rec.get("contract_id") in contract_ids
            and rec.get("route") in ROUTES
            and rec.get("reason") in REASONS
            and isinstance(rec.get("trace_id"), str)
            and _TRACE_ID.match(rec["trace_id"])
        ):
            complete.add(rec["contract_id"])
    return len(complete)


def code_for(data: dict, salt: str) -> str:
    canonical = json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    digest = hashlib.sha256((salt + canonical).encode("utf-8")).digest()
    return base64.b32encode(digest).decode("ascii").lower()[:7]


def write(n: int, records: list[dict], audit_path: Path | None = None) -> str:
    """Write out/checkpoint-<n>.json, print the code and return it."""
    cfg = config.load()
    data = manifest(n, records, audit_path)
    path = config.out_dir(cfg) / f"checkpoint-{n}.json"
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    code = code_for(data, cfg["salt"])
    print(f"Checkpoint C{n}: {len(data['records'])} records written to {path.relative_to(config.ROOT)}")
    print(f"Your C{n} code: {code}")
    return code
