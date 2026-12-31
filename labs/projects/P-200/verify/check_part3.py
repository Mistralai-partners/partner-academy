"""Shape check for Part 3: run it after `run_batch`.

    python verify/check_part3.py

It checks that your files have the right shape: 8 records in out/checkpoint-3.json, each route and
reason from the allowed lists, one audit line per contract with a 32-character trace ID, and a review
queue with a header and only legal or reject rows. It never says whether a route or a reason is right:
the Final Project Check does that.
"""

from __future__ import annotations

import csv
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src import config  # noqa: E402
from src.models import REASONS, ROUTES  # noqa: E402

TRACE_ID = re.compile(r"[0-9a-f]{32}")  # fullmatch: a true full-string match, no trailing newline
QUEUE_HEADER = ["contract_id", "route", "reason", "trace_id"]


def check() -> list[str]:
    cfg = config.load()
    out = ROOT / cfg["paths"]["out"]
    contracts = sorted(p.stem for p in config.path(cfg, "contracts").glob("CT-*.pdf"))
    problems: list[str] = []

    manifest_path = out / "checkpoint-3.json"
    if not manifest_path.exists():
        return ["out/checkpoint-3.json is missing: run_batch must end with checkpoint.write(3, records)."]
    records = json.loads(manifest_path.read_text(encoding="utf-8")).get("records", [])
    if sorted(r.get("contract_id") for r in records) != contracts:
        problems.append(f"checkpoint-3.json has {len(records)} record(s); expected one per contract ({len(contracts)}).")
    for r in records:
        if r.get("route") not in ROUTES:
            problems.append(f"{r.get('contract_id')}: route {r.get('route')!r} is not one of {', '.join(ROUTES)}.")
        if r.get("reason") not in REASONS:
            problems.append(f"{r.get('contract_id')}: reason {r.get('reason')!r} is not an allowed reason.")

    audit_path = out / "audit.jsonl"
    if not audit_path.exists():
        problems.append("out/audit.jsonl is missing.")
    else:
        seen = []
        for n, line in enumerate(audit_path.read_text(encoding="utf-8").splitlines(), start=1):
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                problems.append(f"audit.jsonl line {n} is not JSON.")
                continue
            missing = [k for k in ("contract_id", "route", "reason", "trace_id") if k not in rec]
            if missing:
                problems.append(f"audit.jsonl line {n} has no {', '.join(missing)}.")
            elif not (isinstance(rec["trace_id"], str) and TRACE_ID.fullmatch(rec["trace_id"]) is not None):
                problems.append(f"audit.jsonl line {n}: trace_id is not a 32-character hex trace ID.")
            seen.append(rec.get("contract_id"))
        if sorted(seen) != contracts:
            problems.append(f"audit.jsonl has {len(seen)} line(s); expected exactly one per contract ({len(contracts)}).")

    queue_path = out / "review-queue.csv"
    if not queue_path.exists():
        problems.append("out/review-queue.csv is missing.")
    else:
        with open(queue_path, newline="", encoding="utf-8") as f:
            rows = list(csv.reader(f))
        if not rows or rows[0] != QUEUE_HEADER:
            problems.append(f"review-queue.csv must start with the header {','.join(QUEUE_HEADER)}.")
        for row in rows[1:]:
            if len(row) != len(QUEUE_HEADER) or row[1] not in ("legal", "reject"):
                problems.append(f"review-queue.csv row {row} must be a legal or reject contract with all four columns.")
    return problems


def main() -> int:
    problems = check()
    for p in problems:
        print("FAIL:", p)
    if not problems:
        print("PASS: the Part 3 files have the right shape. (This says nothing about whether the routes are right.)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
