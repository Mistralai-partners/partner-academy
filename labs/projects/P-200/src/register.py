"""A local stand-in for Kesterwold's supplier register: a CSV and a token-shape check.

The real register is Kesterwold's own system, and it needs a token that its procurement team issues
and that the register verifies against the issuer. This teaching stub does none of that: there is
no network call, no issuer verification and no real authentication, only a token-shape check. It
reads data/register/suppliers.csv instead, so every run gets the same answer. It keeps the one
behaviour that matters for the project: without a well-formed token, it refuses.

    lookup("SUP-11", token)  ->  "low" | "medium" | "high"   the supplier's risk tier
                                "not_found"                  a supplier the register doesn't know
                                "denied"                     the token is missing or malformed

A stub can't check a token against the issuer, so it checks the form only: at least 24 characters,
no spaces, and not the placeholder from .env.example. Never log, print or return the token.
"""

from __future__ import annotations

import csv
import re
from functools import lru_cache
from pathlib import Path

from . import config

PLACEHOLDER = "paste-or-generate-with-the-setup-command"
_TOKEN = re.compile(r"^\S{24,}$")
_SUPPLIER_ID = re.compile(r"^SUP-\d{2}$")


@lru_cache(maxsize=1)
def _rows(path: str) -> dict[str, str]:
    with open(path, newline="", encoding="utf-8") as f:
        return {row["supplier_id"]: row["risk_tier"] for row in csv.DictReader(f)}


def token_is_well_formed(token: str | None) -> bool:
    return bool(token) and token != PLACEHOLDER and bool(_TOKEN.match(token))


def lookup(supplier_id: str, token: str | None, path: Path | None = None) -> str:
    """The supplier's risk tier, 'not_found' or 'denied'."""
    if not token_is_well_formed(token):
        return "denied"
    if not _SUPPLIER_ID.match(str(supplier_id or "")):
        return "not_found"
    register = path or config.path(config.load(), "register")
    return _rows(str(register)).get(supplier_id, "not_found")
