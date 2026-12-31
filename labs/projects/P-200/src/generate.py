"""Make the project's synthetic data: the supplier register, 8 contracts, one worked example and the
reviewed batch Part 3 routes.

    python -m src.generate           # rebuild data/ (the files in the repo are already built)
    python -m src.generate --check   # rebuild in memory and confirm it matches the files on disk

Everything is fictional and made from the templates in src/templates/ with the seed in config.yaml.
No model writes any of it. The seed only picks boilerplate sentences and how the scan is rotated and
speckled; the values the playbook rules read are fixed below.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import random
import sys
from pathlib import Path

from . import config
from .pdf import scanned_pdf, text_pdf
from .templates import CLAUSES, HEADER, PREAMBLE, SIGNATURES, VARIANTS

SUPPLIERS = {  # supplier ID: (name, risk tier, or None when the register doesn't know it)
    "SUP-11": ("Veltmark Facilitair BV", "low"),
    "SUP-12": ("Orsendaal Services BV", "low"),
    "SUP-13": ("Kranvelt Systems GmbH", "high"),
    "SUP-14": ("Hollewijk Cleaning BV", "high"),
    "SUP-15": ("Brantsloot IT BV", "medium"),
    "SUP-16": ("Zuidervane Access BV", "low"),
    "SUP-17": ("Ostermeyer Payroll GmbH", "high"),
    "SUP-18": ("Lindqvaart Catering BV", None),
    "SUP-19": ("Merelhaven Logistics BV", "low"),
    "SUP-20": ("Tessendrecht Maintenance BV", "high"),
}

NL = "the Netherlands"
NDA_TERM = "The confidentiality obligations in this agreement last for {} from the date of signature."
SA_TERM = "This agreement runs for {} from the start date."

# Each contract: its type, title, supplier, the values its clauses carry, and its pages
# (a list of clause kinds per page). "scan" marks the contract that arrives as a scanned image.
CONTRACTS = {
    "CT-101": {
        "type": "nda", "title": "Mutual Non-Disclosure Agreement", "supplier": "SUP-11",
        "purpose": "a cleaning tender for Kesterwold's Utrecht campus",
        "term_text": NDA_TERM.format("3 years"), "law": NL,
        "pages": [["confidentiality", "term", "governing_law"]],
    },
    "CT-102": {
        "type": "nda", "title": "Confidentiality Agreement", "supplier": "SUP-12",
        "purpose": "a pilot of new washroom supplies",
        "term_text": NDA_TERM.format("48 months"), "law": "Belgium",
        "pages": [["confidentiality", "term", "governing_law"]],
    },
    "CT-103": {
        "type": "nda", "title": "Mutual Non-Disclosure Agreement", "supplier": "SUP-13",
        "purpose": "an upgrade of the building access systems Kesterwold runs",
        "term_text": NDA_TERM.format("10 years"), "law": NL,
        "pages": [["confidentiality", "term", "governing_law"]],
    },
    "CT-104": {
        "type": "service_agreement", "title": "Cleaning Services Agreement", "supplier": "SUP-14",
        "service": "daily office cleaning",
        "payment_days": 45,
        "liability_text": (
            "Kesterwold's total liability under this agreement is capped at the fees paid in the previous "
            "12 months. The Supplier's liability for damage to Kesterwold property is unlimited."
        ),
        "term_text": SA_TERM.format("2 years"), "law": NL,
        "pages": [["payment", "liability"], ["term", "governing_law"]],
    },
    "CT-105": {
        "type": "service_agreement", "title": "IT Support Services Agreement", "supplier": "SUP-15",
        "service": "IT support for the site offices",
        "payment_days": 60,
        "liability_text": (
            "Kesterwold's liability under this agreement is unlimited. The Supplier's liability is capped "
            "at the fees paid in the previous 12 months."
        ),
        "law": "England and Wales",
        "pages": [["payment", "liability", "governing_law"]],
    },
    "CT-106": {
        "type": "data_processing_agreement", "title": "Data Processing Agreement (visitor access system)",
        "supplier": "SUP-16", "system": "the visitor access system at Kesterwold's campuses",
        "location": "data centres in Frankfurt, Germany", "breach_window": "48 hours", "notice_days": 30,
        "law": NL, "scan": True,
        "pages": [["data_location", "breach_notification", "sub_processors", "governing_law"]],
    },
    "CT-107": {
        "type": "data_processing_agreement", "title": "Data Processing Agreement (payroll software)",
        "supplier": "SUP-17", "system": "the payroll software Kesterwold uses for its staff",
        "location": "data centres in Singapore", "breach_window": "7 days", "notice_days": 30,
        "law": NL,
        "pages": [["data_location", "breach_notification", "sub_processors"], ["governing_law"]],
    },
    "CT-108": {
        "type": "data_processing_agreement", "title": "Data Processing Agreement (catering ordering app)",
        "supplier": "SUP-18", "system": "the catering ordering app on Kesterwold's campuses",
        "location": "data centres in Dublin, Ireland", "breach_window": "24 hours", "notice_days": 30,
        "law": NL,
        "pages": [["data_location", "breach_notification", "sub_processors", "governing_law"]],
    },
}

# The worked example in Part 3: outside the batch, in no checkpoint.
EXAMPLE = {
    "CT-100": {
        "type": "service_agreement", "title": "Facilities Maintenance Services Agreement", "supplier": "SUP-20",
        "service": "planned building maintenance",
        "payment_days": 14,
        "liability_text": (
            "Kesterwold's total liability under this agreement is capped at the fees paid in the previous "
            "12 months."
        ),
        "term_text": SA_TERM.format("1 year"), "law": NL,
        "pages": [["payment", "liability", "term", "governing_law"]],
    }
}

# The stored review of the worked example, so Part 3 can show the policy without an API call.
# Synthetic fixture: the trace ID is a made-up 32-lowercase-hex value, trace_readable is asserted,
# and every evidence quote is an exact sentence from the CT-100 templates, so the fail-closed
# router still demonstrates the intended worked result legal/PB-04.
EXAMPLE_REVIEW = {
    "contract_id": "CT-100",
    "contract_type": "service_agreement",
    "supplier_id": "SUP-20",
    "supplier_tier": "high",
    "checks": [
        {"rule_id": "PB-02", "deviates": False,
         "evidence": "This agreement is governed by the laws of the Netherlands."},
        {"rule_id": "PB-03", "deviates": False,
         "evidence": "Kesterwold's total liability under this agreement is capped at the fees paid in the previous 12 months."},
        {"rule_id": "PB-04", "deviates": True,
         "evidence": "Kesterwold pays each undisputed invoice within 14 days of receiving it."},
    ],
    "flagged": ["PB-04"],
    "review_complete": True,
    "trace_readable": True,
    "trace_id": "0123456789abcdef0123456789abcdef",
}


# The reviewed batch Part 3 routes: this week's 8 contracts as Ineke's team hands them over, one saved
# review per contract, in the shape Part 2's batch cell saves. Synthetic fixture: no model wrote it.
# Every trace ID is made up ("b" + 28 zeros + the contract number), a valid 32-lowercase-hex value that
# is not a real trace. Every evidence quote is the clause's first sentence, rendered from the same
# CONTRACTS values and templates as the PDFs, so the quotes can't drift from the contracts.
# CT-106 is incomplete on purpose: its review looks clean, but its trace couldn't be read back, so
# trace_readable and review_complete are False and the routing policy must fail closed (step 1).
# Contract ID: (supplier tier, flagged rule IDs, review_complete, trace_readable)
BATCH_REVIEWS = {
    "CT-101": ("low", [], True, True),
    "CT-102": ("low", ["PB-02"], True, True),
    "CT-103": ("high", ["PB-01"], True, True),
    "CT-104": ("high", [], True, True),
    "CT-105": ("medium", ["PB-02", "PB-03"], True, True),
    "CT-106": ("low", [], False, False),
    "CT-107": ("high", ["PB-05", "PB-07"], True, True),
    "CT-108": ("not_found", [], True, True),
}

# The rules that apply to each contract type, and the clause each rule reads (data/playbook.md).
APPLICABLE_RULES = {
    "nda": ("PB-01", "PB-02"),
    "service_agreement": ("PB-02", "PB-03", "PB-04"),
    "data_processing_agreement": ("PB-02", "PB-05", "PB-06", "PB-07"),
}
RULE_CLAUSE = {
    "PB-01": "term", "PB-02": "governing_law", "PB-03": "liability", "PB-04": "payment",
    "PB-05": "data_location", "PB-06": "sub_processors", "PB-07": "breach_notification",
}


def _values(cid: str, spec: dict) -> dict:
    name = SUPPLIERS[spec["supplier"]][0]
    return {**spec, "contract_id": cid, "supplier_id": spec["supplier"], "supplier_name": name}


def clause_sentence(cid: str, kind: str) -> str:
    """The first sentence of one clause of a batch contract, exactly as the contract prints it."""
    text = CLAUSES[kind][1].substitute(_values(cid, CONTRACTS[cid]), variant="").strip()
    first = text.split(". ")[0]
    return first if first.endswith(".") else first + "."


def batch_review(cid: str) -> dict:
    """One saved review of the reviewed batch (see BATCH_REVIEWS)."""
    spec = CONTRACTS[cid]
    tier, flagged, complete, readable = BATCH_REVIEWS[cid]
    checks = [{"rule_id": r, "deviates": r in flagged, "evidence": clause_sentence(cid, RULE_CLAUSE[r])}
              for r in APPLICABLE_RULES[spec["type"]]]
    return {
        "contract_id": cid,
        "contract_type": spec["type"],
        "supplier_id": spec["supplier"],
        "supplier_tier": tier,
        "checks": checks,
        "library_used": True,
        "flagged": sorted(flagged),
        "review_complete": complete,
        "trace_id": "b" + "0" * 28 + cid[3:],
        "trace_readable": readable,
        "cra_spans": 2,
    }


def _pages(cid: str, spec: dict, rng: random.Random) -> list[list[tuple[str, str]]]:
    values = _values(cid, spec)
    header = HEADER.substitute(values).split("\n")
    first: list[tuple[str, str]] = []
    for line in header:
        if line.startswith("# "):
            first.append(("title", line[2:]))
        elif line:
            first.append(("body", line))
    first.append(("body", PREAMBLE[spec["type"]].substitute(values)))
    pages = [first]
    number = 1
    for i, kinds in enumerate(spec["pages"]):
        page = pages[0] if i == 0 else []
        if i > 0:
            pages.append(page)
            page.append(("body", f"Contract ID: {cid} (continued)"))
        for kind in kinds:
            heading, body = CLAUSES[kind]
            variant = rng.choice(VARIANTS[kind]) if kind in VARIANTS else ""
            page.append(("heading", f"{number}. {heading}"))
            page.append(("body", body.substitute(values, variant=variant).strip()))
            number += 1
    pages[-1].append(("body", ""))
    pages[-1].append(("body", SIGNATURES))
    return pages


def build(seed: int) -> dict[str, bytes]:
    """Every data file, as bytes, by path relative to the project folder."""
    files: dict[str, bytes] = {}
    for group, folder in ((CONTRACTS, "data/contracts"), (EXAMPLE, "data/example")):
        for cid, spec in group.items():
            rng = random.Random(f"{seed}-{cid}")
            pages = _pages(cid, spec, rng)
            files[f"{folder}/{cid}.pdf"] = scanned_pdf(pages, rng) if spec.get("scan") else text_pdf(pages)
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(["supplier_id", "name", "risk_tier"])
    for sid, (name, tier) in SUPPLIERS.items():
        if tier is not None:
            writer.writerow([sid, name, tier])
    files["data/register/suppliers.csv"] = buf.getvalue().encode("utf-8")
    files["data/example/CT-100-review.json"] = (json.dumps(EXAMPLE_REVIEW, indent=2) + "\n").encode("utf-8")
    for cid in BATCH_REVIEWS:
        files[f"data/reviewed-batch/{cid}.json"] = (json.dumps(batch_review(cid), indent=2) + "\n").encode("utf-8")
    return files


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Make the project's synthetic data.")
    ap.add_argument("--check", action="store_true", help="compare with the files on disk; write nothing")
    args = ap.parse_args(argv)
    files = build(config.load()["seed"])
    if args.check:
        differ = [p for p, data in files.items() if not (config.ROOT / p).exists() or (config.ROOT / p).read_bytes() != data]
        print("Data matches the generator." if not differ else "Differs from the generator: " + ", ".join(differ))
        return 1 if differ else 0
    for rel, data in files.items():
        target = config.ROOT / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        print(f"wrote {rel}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
