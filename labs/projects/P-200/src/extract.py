"""Part 1 helpers: send a local PDF to Document AI, and keep what comes back.

    response = ocr(client, path, model, pages=[0], schema=ContractTypeOnly, prompt=...)
    record = to_record(path, response)
    save(record, response)

Local PDFs go to Document AI as a base64 data URL, so nothing is uploaded or stored first.
Calls that hit a rate limit or another passing error are retried with a growing pause (src/retry.py).
"""

from __future__ import annotations

import base64
import json
import re
from pathlib import Path

from mistralai.extra import response_format_from_pydantic_model

from . import config
from .models import CONTRACT_TYPES
from .retry import with_backoff

_SUPPLIER = re.compile(r"\bSUP-\d{2}\b")
_CONTRACT_ID = re.compile(r"CT-\d{3}")   # fullmatch: no partial or trailing-newline matches
_SUPPLIER_ID = re.compile(r"SUP-\d{2}")


def validate_record(record: dict) -> dict:
    """Early, readable shape checks on one extracted contract: a contract ID, a known contract
    type and a supplier ID. Raises ValueError with a readable message on a bad field."""
    cid = record.get("contract_id")
    if not isinstance(cid, str) or _CONTRACT_ID.fullmatch(cid) is None:
        raise ValueError(f"contract_id {cid!r} is not a contract ID such as CT-101")
    ctype = record.get("contract_type")
    if ctype not in CONTRACT_TYPES:
        raise ValueError(f"contract_type {ctype!r} is not one of {', '.join(CONTRACT_TYPES)}")
    sid = record.get("supplier_id")
    if not isinstance(sid, str) or _SUPPLIER_ID.fullmatch(sid) is None:
        raise ValueError(f"supplier_id {sid!r} is not a supplier ID such as SUP-11")
    return record


def ocr(client, path: Path, model: str, pages: list[int] | None = None, schema=None, prompt: str | None = None):
    """Document AI on one local PDF. `pages=None` reads every page."""
    data = base64.b64encode(Path(path).read_bytes()).decode("ascii")
    kwargs = {
        "model": model,
        "document": {"type": "document_url", "document_url": f"data:application/pdf;base64,{data}"},
    }
    if pages is not None:
        kwargs["pages"] = pages
    if schema is not None:
        kwargs["document_annotation_format"] = response_format_from_pydantic_model(schema)
    if prompt:
        kwargs["document_annotation_prompt"] = prompt
    return with_backoff(client.ocr.process, **kwargs)


def markdown(response) -> str:
    """The text of every page Document AI returned, pages separated by a rule."""
    return "\n\n---\n\n".join(page.markdown for page in response.pages)


def to_record(path: Path, response) -> dict:
    """One contract's fields: its ID (the file name), the annotation, and the page count."""
    annotation = json.loads(response.document_annotation or "{}")
    text = markdown(response)
    supplier = _SUPPLIER.search(text)
    return validate_record({
        "contract_id": Path(path).stem,
        "contract_type": annotation.get("contract_type"),
        "clauses": sorted(annotation.get("clauses", [])),
        "page_count": len(response.pages),
        "supplier_id": supplier.group(0) if supplier else None,
    })


def save(record: dict, response) -> None:
    """Keep the record and the page text in out/extract/, for Part 2."""
    folder = config.out_dir(config.load(), "extract")
    (folder / f"{record['contract_id']}.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    (folder / f"{record['contract_id']}.md").write_text(markdown(response), encoding="utf-8")


def load_all() -> list[dict]:
    """Every saved extraction, each with its page text under 'markdown', in contract ID order.

    Each saved file must carry its own source filename's contract ID and one of the project's
    batch contract IDs, so a saved CT-101 file cannot supply CT-102 identity with CT-101 Markdown.
    """
    from .checkpoint import known_contract_ids

    folder = config.out_dir(config.load(), "extract")
    known = known_contract_ids()
    records = []
    for path in sorted(folder.glob("CT-*.json")):
        record = validate_record(json.loads(path.read_text(encoding="utf-8")))
        if record["contract_id"] != path.stem:
            raise ValueError(f"{path.name} holds contract_id {record['contract_id']!r}: a saved record must carry its own source file's ID")
        if record["contract_id"] not in known:
            raise ValueError(f"contract_id {record['contract_id']!r} is not one of this project's batch contracts ({', '.join(sorted(known))})")
        record["markdown"] = path.with_suffix(".md").read_text(encoding="utf-8")
        records.append(record)
    return records
