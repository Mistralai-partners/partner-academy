"""Project settings from config.yaml, and the project's folders."""

from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent


def load(path: Path | None = None) -> dict:
    """Read config.yaml. Paths in it are relative to the project folder."""
    return yaml.safe_load((path or ROOT / "config.yaml").read_text(encoding="utf-8"))


def path(cfg: dict, key: str) -> Path:
    """An absolute path from the `paths` section of config.yaml."""
    return ROOT / cfg["paths"][key]


def out_dir(cfg: dict, *parts: str) -> Path:
    """A folder under out/, created if it doesn't exist."""
    folder = ROOT.joinpath(cfg["paths"]["out"], *parts)
    folder.mkdir(parents=True, exist_ok=True)
    return folder
