"""Rulebook: Open-source B2B contract redlining & Living Playbook engine."""

from __future__ import annotations

import tomllib
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path


def _detect_version() -> str:
    """Return the package version from installed metadata (single source: pyproject.toml)."""
    try:
        # Distribution name is rulebook-legal (WC-29); the import
        # package stays rulebook.
        return version("rulebook-legal")
    except PackageNotFoundError:
        pass
    # Source-tree fallback when the package is not installed: pyproject.toml
    # sits two levels above src/rulebook/__init__.py.
    try:
        pyproject_path = Path(__file__).resolve().parents[2] / "pyproject.toml"
        with pyproject_path.open("rb") as fh:
            return str(tomllib.load(fh)["project"]["version"])
    except (OSError, tomllib.TOMLDecodeError, KeyError, TypeError):
        return "0.0.0+unknown"


__version__ = _detect_version()

__all__ = ["__version__"]
