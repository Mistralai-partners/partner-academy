"""Run project.ipynb top to bottom in a new Python process, up to a checkpoint, and print its code.

    python verify/run_checkpoint.py 1          # Part 1, then print the C1 code
    python verify/run_checkpoint.py 3          # Parts 1, 2 and 3, then print the C3 code
    python verify/run_checkpoint.py 2 --with-checks

It's the same as restarting the kernel and running every cell, with nothing left over from earlier
attempts. It runs your code as it is in the saved notebook, so save it first. It makes the same
paid API calls the notebook makes. The check cells are skipped unless you add --with-checks; the
clean-up cell runs at the end, so the playbook library it creates is deleted again.

The code is the last line it prints. Everything else goes to the error stream.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import sys
import traceback
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def code_cells(notebook: Path) -> list[tuple[int, str, list[str]]]:
    nb = json.loads(notebook.read_text(encoding="utf-8"))
    cells = []
    for i, cell in enumerate(nb["cells"]):
        if cell["cell_type"] != "code":
            continue
        source = "".join(cell["source"]) if isinstance(cell["source"], list) else cell["source"]
        cells.append((i, source, list(cell.get("metadata", {}).get("tags", []))))
    return cells


def run(n: int, notebook: Path, with_checks: bool) -> str:
    os.chdir(ROOT)
    sys.path.insert(0, str(ROOT))
    from src import checkpoint, config

    manifest_path = config.out_dir(config.load()) / f"checkpoint-{n}.json"
    manifest_path.unlink(missing_ok=True)
    cells = code_cells(notebook)
    if not any(f"checkpoint-{n}" in tags for _, _, tags in cells):
        raise SystemExit(f"No cell tagged checkpoint-{n} in {notebook.name}.")

    # Cells run in one module, like a notebook kernel's namespace. Registering it lets libraries that
    # look classes up by module (pydantic does) find what the cells define.
    module = types.ModuleType("__notebook__")
    sys.modules["__notebook__"] = module
    namespace = module.__dict__
    try:
        with contextlib.redirect_stdout(sys.stderr):
            for index, source, tags in cells:
                if "cleanup" in tags or ("check" in tags and not with_checks):
                    continue
                try:
                    exec(compile(source, f"<cell {index}>", "exec"), namespace)
                except Exception:
                    if "check" in tags or "example" in tags:
                        print(f"[cell {index}] did not pass:", file=sys.stderr)
                        traceback.print_exc()
                        continue
                    raise
                if f"checkpoint-{n}" in tags:
                    break
    finally:
        with contextlib.redirect_stdout(sys.stderr):
            for index, source, tags in cells:
                if "cleanup" in tags:
                    try:
                        exec(compile(source, f"<cell {index}>", "exec"), namespace)
                    except Exception:
                        traceback.print_exc()

    if not manifest_path.exists():
        raise SystemExit(f"The checkpoint-{n} cell ran but wrote no manifest.")
    return checkpoint.code_for(json.loads(manifest_path.read_text(encoding="utf-8")), config.load()["salt"])


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Run the notebook up to a checkpoint and print its code.")
    ap.add_argument("checkpoint", type=int, choices=(1, 2, 3))
    ap.add_argument("--notebook", default="project.ipynb", help="the notebook to run (default project.ipynb)")
    ap.add_argument("--with-checks", action="store_true", help="also run the check cells")
    args = ap.parse_args(argv)
    code = run(args.checkpoint, ROOT / args.notebook, args.with_checks)
    print(f"C{args.checkpoint} code:", file=sys.stderr)
    print(code)
    return 0


if __name__ == "__main__":
    sys.exit(main())
