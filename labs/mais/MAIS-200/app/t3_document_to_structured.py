#!/usr/bin/env python
"""Task 3 (SOLUTION) - Turn a document into structured data with Document AI.

Behavior (maps to MAIS-200 Lessons 4 and 5): plain OCR gives you text; to get typed fields a
downstream system can rely on, describe them as a JSON schema (DOC_SCHEMA), wrap it as a JSON
schema response format (DOC_FORMAT) and pass it as `document_annotation_format`. The OCR result
then carries `document_annotation`, a JSON string that json.loads turns into a dict of fields.
For documents with merged-cell tables, add `table_format="html"` to the same call (Lesson 5).

Grounded SDK calls (mistralai 3.x, installed by mistralai-agents>=1.2.1,<1.3; run unchanged live
on 2026-12-16 with mistralai 3.12.0):
  - client.ocr.process(model="mistral-ocr-4-1",
        document=DocumentURLChunk(document_url=...),
        document_annotation_format={"type": "json_schema",
                                    "json_schema": {"name": ..., "schema": {...}}},
        table_format=None | "markdown" | "html")
        -> response.document_annotation  (JSON string matching the schema)
  - DOC_FORMAT has the shape mistralai.extra.response_format_from_pydantic_model returns.
Source: platform-docs-public annotations.mdx + basic_ocr.mdx + the installed package.
Live only: needs MISTRAL_API_KEY in this folder's .env or the environment.
Run from this folder (the course's one lab environment):
  uv run --no-project --python 3.12 --with 'mistralai-agents>=1.2.1,<1.3' \
      --with python-dotenv python t3_document_to_structured.py
"""
import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from mistralai.client import Mistral
from mistralai.client.models import DocumentURLChunk

load_dotenv(Path(__file__).with_name(".env"))  # this folder's .env only, never a parent folder's

# A stable, publicly hosted document to extract from.
DOC_URL = "https://arxiv.org/pdf/2201.04234"

DOC_SCHEMA = {
    "type": "object",
    "properties": {
        "language": {"type": "string", "description": "The primary language of the document."},
        "title": {"type": "string", "description": "The document title."},
        "keywords": {
            "type": "array",
            "items": {"type": "string"},
            "description": "A few key topic words.",
        },
    },
    "required": ["language", "title", "keywords"],
}

DOC_FORMAT = {
    "type": "json_schema",
    "json_schema": {"name": "DocMeta", "schema": DOC_SCHEMA},
}


def extract(client):
    resp = client.ocr.process(
        model="mistral-ocr-4-1",
        document=DocumentURLChunk(document_url=DOC_URL),
        document_annotation_format=DOC_FORMAT,
    )
    return json.loads(resp.document_annotation)


def main():
    client = Mistral(api_key=os.environ["MISTRAL_API_KEY"])
    annotation = extract(client)
    print(f"document_annotation={annotation!r}")

    # Acceptance contract: the schema was applied and the fields hold real content.
    assert annotation, "no structured annotation returned (document_annotation_format not applied)"
    assert annotation.get("language"), "language field empty"
    assert annotation.get("title"), "title field empty"
    print("TASK3 PASS")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # noqa: BLE001
        print(f"TASK3 FAIL: {e}")
        sys.exit(1)
