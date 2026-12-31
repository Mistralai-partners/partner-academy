"""Put a supplier register token in .env as CRA_REGISTRY_TOKEN, without showing it.

Run it from the project folder:

    python -m src.setup_token            # write a fresh random token
    python -m src.setup_token --enter    # type or paste a token you already have (hidden input)
    python -m src.setup_token --replace  # overwrite a token that's already there

It creates .env from .env.example if needed, writes CRA_REGISTRY_TOKEN, and leaves every other line
as it was. It never prints the token. In the project, the fresh random value stands in for an
issuer-provided token: nothing verifies it against an issuer, and the local register stub checks
its shape only. A deployment binds the CRA_REGISTRY_TOKEN environment variable to the workspace
secret instead of reading .env.

Next, create the workspace secret cra_registry_token in the Studio console with the same value
(copy it from .env). The notebook reads .env; a deployment reads the secret.
"""

from __future__ import annotations

import argparse
import getpass
import os
import re
import secrets
import sys
from pathlib import Path

from .register import token_is_well_formed

ROOT = Path(__file__).resolve().parent.parent
VAR = "CRA_REGISTRY_TOKEN"
_LINE = re.compile(rf"^\s*{VAR}\s*=(.*)$")


def current_value(lines: list[str]) -> str | None:
    for line in lines:
        m = _LINE.match(line)
        if m:
            return m.group(1).strip().strip('"').strip("'")
    return None


def write_token(env_path: Path, token: str) -> None:
    lines = env_path.read_text(encoding="utf-8").splitlines() if env_path.exists() else []
    new_line = f"{VAR}={token}"
    replaced = False
    for i, line in enumerate(lines):
        if _LINE.match(line):
            lines[i] = new_line
            replaced = True
    if not replaced:
        lines.append(new_line)
    write_private(env_path, "\n".join(lines) + "\n")


def write_private(path: Path, text: str) -> None:
    """Write text to path, readable by the owner only (0600) from the moment the file exists.

    A new file is created with 0600; an existing one is tightened to 0600 before it's written.
    Where permissions don't apply (Windows), it writes the file as usual.
    """
    if path.exists():
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)


def gitignored(root: Path) -> bool:
    gitignore = root / ".gitignore"
    if not gitignore.exists():
        return False
    return any(line.strip() in (".env", "/.env") for line in gitignore.read_text(encoding="utf-8").splitlines())


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Write CRA_REGISTRY_TOKEN to .env without printing it.")
    ap.add_argument("--enter", action="store_true", help="type or paste an existing token (hidden input)")
    ap.add_argument("--replace", action="store_true", help="overwrite a token that's already in .env")
    args = ap.parse_args(argv)

    env_path = ROOT / ".env"
    example = ROOT / ".env.example"
    if not env_path.exists() and example.exists():
        write_private(env_path, example.read_text(encoding="utf-8"))

    lines = env_path.read_text(encoding="utf-8").splitlines() if env_path.exists() else []
    if token_is_well_formed(current_value(lines)) and not args.replace:
        print(f"{VAR} is already set in .env. Nothing changed (use --replace to write a new one).")
        return 0

    if args.enter:
        token = getpass.getpass(f"{VAR} (input hidden): ").strip()
        if not token_is_well_formed(token):
            print("That token is too short or has spaces: it needs at least 24 characters. Nothing changed.")
            return 1
    else:
        token = secrets.token_urlsafe(32)

    write_token(env_path, token)
    print(f"Wrote {VAR} to .env (value not shown).")
    if not gitignored(ROOT):
        print("Warning: .env is not listed in .gitignore. Add it before you commit anything.")
    print("Next: in the Studio console, create the workspace secret cra_registry_token with the same value.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
