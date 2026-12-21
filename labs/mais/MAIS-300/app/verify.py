#!/usr/bin/env python3
"""Acceptance check for the MAIS-300 walkthrough lab.

Run from this folder after reading the working code:

    python3 verify.py

Stage 1 runs the offline, deterministic test suite against the mais/ package in
the course's one environment: the Agents SDK, mistralai-agents pinned to
>=1.2.1,<1.3 on Python 3.12 or later (which installs mistralai 3.12.0). The tests
exercise every fixed behavior (streaming fold, retry policy, RAG chunking, cosine
ranking, branch entries, embedding cost) using the real SDK types but no network.

Stage 2 runs the Lesson 10 checks (tests/test_l10.py) in the same environment plus
the lesson's second package, mistralai-evaluations==0.11.6: the shipped data, the
live eval and results call shapes against the SDK models, the Judge's template
variables, and a local validation run with a stand-in model. Network access is
blocked inside the tests.

Prints RESULT: PASS and exits 0 only when every check holds. No API key is needed.
"""

import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))

AGENTS_PIN = "mistralai-agents>=1.2.1,<1.3"

L10_PINS = [
    "--python",
    "3.12",
    "--with",
    AGENTS_PIN,
    "--with",
    "mistralai-evaluations==0.11.6",
    "--with",
    "jinja2",
    "--with",
    "python-dotenv",
    "--with",
    "pytest",
]


def run(title, cmd):
    print(f"-- {title}")
    result = subprocess.run(
        cmd,
        cwd=HERE,
        env={**os.environ, "PYTHONPATH": HERE},
        capture_output=True,
        text=True,
    )
    print(result.stdout)
    if result.stderr:
        print(result.stderr)
    return result.returncode


def main():
    print("== Verifying MAIS-300 lab ==")

    uv = shutil.which("uv")
    if uv:
        base = [uv, "run", "--no-project", "--python", "3.12"]
        suite = base + ["--with", AGENTS_PIN, "--with", "pytest"]
        code = run(
            f"Lessons 1 to 9 (one environment: {AGENTS_PIN} on Python 3.12)",
            suite + ["python", "-m", "pytest", "tests", "-q"],
        )
        l10 = base + L10_PINS + ["python", "-m", "pytest", "tests/test_l10.py", "-q"]
        code = code or run(
            "Lesson 10 (Python 3.12, mistralai-evaluations==0.11.6 on top of the same pin)",
            l10,
        )
    else:
        print(
            "uv not found: running in this Python. Lesson 10 checks skip without its packages."
        )
        code = run("Test suite", [sys.executable, "-m", "pytest", "tests", "-q", "-rs"])

    print("RESULT: PASS" if code == 0 else "RESULT: FAIL")
    sys.exit(code)


if __name__ == "__main__":
    main()
