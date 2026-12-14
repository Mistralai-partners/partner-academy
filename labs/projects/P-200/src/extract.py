"""Part 1 helpers: send a local PDF to Document AI, and keep what comes back.

    response = ocr(client, path, model, pages=[0], schema=ContractTypeOnly, prompt=...)
    record = to_record(path, response)
    save(record, response)

Local PDFs go to Document AI as a base64 data URL, so nothing is uploaded or stored first.
Calls that hit a rate limit (HTTP 429) are retried with a growing pause (src/retry.py).
"""

from __future__ import annotations

import base64
import json
import re
from pathlib import Path

from mistralai.extra import response_format_from_pydantic_model

from . import config
from .retry import with_backoff

_SUPPLIER = re.compile(r"\bSUP-\d{2}\b")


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
    return {
        "contract_id": Path(path).stem,
        "contract_type": annotation.get("contract_type"),
        "clauses": sorted(annotation.get("clauses", [])),
        "page_count": len(response.pages),
        "supplier_id": supplier.group(0) if supplier else None,
    }


def save(record: dict, response) -> None:
    """Keep the record and the page text in out/extract/, for Part 2."""
    folder = config.out_dir(config.load(), "extract")
    (folder / f"{record['contract_id']}.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    (folder / f"{record['contract_id']}.md").write_text(markdown(response), encoding="utf-8")


def load_all() -> list[dict]:
    """Every saved extraction, each with its page text under 'markdown', in contract ID order."""
    folder = config.out_dir(config.load(), "extract")
    records = []
    for path in sorted(folder.glob("CT-*.json")):
        record = json.loads(path.read_text(encoding="utf-8"))
        record["markdown"] = path.with_suffix(".md").read_text(encoding="utf-8")
        records.append(record)
    return records
