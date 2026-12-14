"""WC-02 version consistency check and sync for Rulebook releases.

Single source of truth: ``[project] version`` in ``pyproject.toml`` (PEP 440,
for example ``0.2.0b0``). Every other version string is either derived from
that value at runtime (``rulebook.__version__`` via importlib.metadata, the
CLI ``--version`` flag, the FastAPI app version, and the default
``Playbook.version`` stamp) or is a static file rewritten by ``--sync``:

- ``web/package.json``: npm semver derived from PEP 440
  (``aN`` -> ``-alpha.N``, ``bN`` -> ``-beta.N``, ``rcN`` -> ``-rc.N``).
- ``word-addin/manifest.xml``: Office requires a four-part numeric version,
  so the numeric core is padded with the prerelease number (``0`` for a
  final release). Note beta.0 and the matching final share ``.0`` here.
  The production manifest is generated from
  ``word-addin/manifest.production.xml.template`` by
  ``scripts/build_word_manifest.py`` (WC-31) and takes the same version.
- ``examples/sample_playbook.yaml``: the PEP 440 value verbatim, so the
  example playbook is stamped with the release that ships it.

Usage:
    uv run python scripts/check_versions.py          # exit 1 on any drift
    uv run python scripts/check_versions.py --sync   # rewrite static files

After editing the version in ``pyproject.toml``, run ``--sync`` and then
``uv lock`` so ``uv.lock`` picks up the new package version. The check also
fails if ``.env.example`` drifts from the ``RulebookSettings`` defaults.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import tomllib
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

_PEP440_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)(?:(a|b|rc)(\d+))?(?:\.post(\d+))?(?:\.dev(\d+))?$")
_PRE_LABELS = {"a": "alpha", "b": "beta", "rc": "rc"}


def _parse_pep440(version: str) -> tuple[tuple[int, int, int], str | None, int]:
    match = _PEP440_RE.match(version.strip())
    if not match:
        raise ValueError(f"Unsupported PEP 440 version for derivation: {version!r}")
    major, minor, patch, pre_label, pre_num, post_num, dev_num = match.groups()
    if post_num is not None or dev_num is not None:
        raise ValueError(f"Unsupported PEP 440 version for derivation (post/dev): {version!r}")
    core = (int(major), int(minor), int(patch))
    return core, pre_label, int(pre_num) if pre_num is not None else 0


def to_npm_version(pep440_version: str) -> str:
    """Derive the npm semver string for ``web/package.json`` from PEP 440."""
    (major, minor, patch), pre_label, pre_num = _parse_pep440(pep440_version)
    core = f"{major}.{minor}.{patch}"
    if pre_label is None:
        return core
    return f"{core}-{_PRE_LABELS[pre_label]}.{pre_num}"


def to_office_version(pep440_version: str) -> str:
    """Derive the four-part numeric Office manifest version from PEP 440."""
    (major, minor, patch), pre_label, pre_num = _parse_pep440(pep440_version)
    fourth = pre_num if pre_label is not None else 0
    return f"{major}.{minor}.{patch}.{fourth}"


def pyproject_version(root: Path) -> str:
    with (root / "pyproject.toml").open("rb") as fh:
        return str(tomllib.load(fh)["project"]["version"])


def read_web_version(root: Path) -> str:
    data = json.loads((root / "web" / "package.json").read_text(encoding="utf-8"))
    return str(data["version"])


def read_manifest_version(root: Path) -> str:
    text = (root / "word-addin" / "manifest.xml").read_text(encoding="utf-8")
    match = re.search(r"<Version>([^<]+)</Version>", text)
    if not match:
        raise ValueError("No <Version> element found in word-addin/manifest.xml")
    return match.group(1).strip()


def read_sample_playbook_version(root: Path) -> str:
    text = (root / "examples" / "sample_playbook.yaml").read_text(encoding="utf-8")
    match = re.search(r'^version:\s*"([^"]+)"', text, flags=re.MULTILINE)
    if not match:
        raise ValueError("No version line found in examples/sample_playbook.yaml")
    return match.group(1).strip()


def _parse_env_example(root: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for raw_line in (root / ".env.example").read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        values[key.strip()] = value.strip()
    return values


def _config_defaults() -> tuple[str, str, str, str, str, str, str, str, str, str, str, str, str]:
    src_dir = REPO_ROOT / "src"
    if str(src_dir) not in sys.path:
        sys.path.insert(0, str(src_dir))
    from rulebook.config import RulebookSettings

    # api_key is passed explicitly empty: the drift gate checks the shipped
    # code default, and the value must never be read from the operator
    # environment here (it would otherwise flow into mismatch messages).
    settings = RulebookSettings(_env_file=None, api_key="")
    return (
        str(settings.reasoning_effort),
        str(settings.openrouter_max_tokens),
        str(settings.max_upload_bytes),
        str(settings.max_upload_files),
        str(settings.max_docx_uncompressed_bytes),
        str(settings.max_docx_zip_entries),
        settings.api_key.get_secret_value(),
        str(settings.log_level),
        str(settings.rate_limit_window_seconds),
        str(settings.rate_limit_reviews),
        str(settings.rate_limit_onboarding),
        str(settings.invariant_policy),
        str(settings.max_edits_per_10k_words),
    )


def check_versions(root: Path) -> list[str]:
    """Return a list of drift descriptions; an empty list means all in sync."""
    canonical = pyproject_version(root)
    expected_npm = to_npm_version(canonical)
    expected_office = to_office_version(canonical)
    mismatches: list[str] = []

    checks: list[tuple[str, str, str]] = [
        ("web/package.json", read_web_version(root), expected_npm),
        ("word-addin/manifest.xml", read_manifest_version(root), expected_office),
        (
            "examples/sample_playbook.yaml",
            read_sample_playbook_version(root),
            canonical,
        ),
    ]
    # Runtime version (importlib.metadata / pyproject fallback in __init__.py).
    src_dir = REPO_ROOT / "src"
    if str(src_dir) not in sys.path:
        sys.path.insert(0, str(src_dir))
    from rulebook import __version__

    checks.append(("rulebook.__version__", __version__, canonical))
    for location, actual, expected in checks:
        if actual != expected:
            mismatches.append(f"{location}: found {actual!r}, expected {expected!r}")

    env_values = _parse_env_example(root)
    (
        default_effort,
        default_tokens,
        default_upload_bytes,
        default_upload_files,
        default_uncompressed_bytes,
        default_zip_entries,
        default_api_key,
        default_log_level,
        default_rate_window,
        default_rate_reviews,
        default_rate_onboarding,
        default_invariant_policy,
        default_max_edits_per_10k,
    ) = _config_defaults()
    env_checks = [
        (
            ".env.example RULEBOOK_REASONING_EFFORT",
            env_values.get("RULEBOOK_REASONING_EFFORT", "<missing>"),
            default_effort,
        ),
        (
            ".env.example RULEBOOK_OPENROUTER_MAX_TOKENS",
            env_values.get("RULEBOOK_OPENROUTER_MAX_TOKENS", "<missing>"),
            default_tokens,
        ),
        (
            ".env.example RULEBOOK_MAX_UPLOAD_BYTES",
            env_values.get("RULEBOOK_MAX_UPLOAD_BYTES", "<missing>"),
            default_upload_bytes,
        ),
        (
            ".env.example RULEBOOK_MAX_UPLOAD_FILES",
            env_values.get("RULEBOOK_MAX_UPLOAD_FILES", "<missing>"),
            default_upload_files,
        ),
        (
            ".env.example RULEBOOK_MAX_DOCX_UNCOMPRESSED_BYTES",
            env_values.get("RULEBOOK_MAX_DOCX_UNCOMPRESSED_BYTES", "<missing>"),
            default_uncompressed_bytes,
        ),
        (
            ".env.example RULEBOOK_MAX_DOCX_ZIP_ENTRIES",
            env_values.get("RULEBOOK_MAX_DOCX_ZIP_ENTRIES", "<missing>"),
            default_zip_entries,
        ),
        (
            ".env.example RULEBOOK_LOG_LEVEL",
            env_values.get("RULEBOOK_LOG_LEVEL", "<missing>"),
            default_log_level,
        ),
        (
            ".env.example RULEBOOK_RATE_LIMIT_WINDOW_SECONDS",
            env_values.get("RULEBOOK_RATE_LIMIT_WINDOW_SECONDS", "<missing>"),
            default_rate_window,
        ),
        (
            ".env.example RULEBOOK_RATE_LIMIT_REVIEWS",
            env_values.get("RULEBOOK_RATE_LIMIT_REVIEWS", "<missing>"),
            default_rate_reviews,
        ),
        (
            ".env.example RULEBOOK_RATE_LIMIT_ONBOARDING",
            env_values.get("RULEBOOK_RATE_LIMIT_ONBOARDING", "<missing>"),
            default_rate_onboarding,
        ),
        (
            ".env.example RULEBOOK_INVARIANT_POLICY",
            env_values.get("RULEBOOK_INVARIANT_POLICY", "<missing>"),
            default_invariant_policy,
        ),
        (
            ".env.example RULEBOOK_MAX_EDITS_PER_10K_WORDS",
            env_values.get("RULEBOOK_MAX_EDITS_PER_10K_WORDS", "<missing>"),
            default_max_edits_per_10k,
        ),
    ]
    for location, actual, expected in env_checks:
        if actual != expected:
            mismatches.append(f"{location}: found {actual!r}, expected {expected!r}")
    # The API key pair is compared without ever printing either value:
    # mismatch output goes to CI and terminal logs, and the shipped
    # default is empty, so a non-empty example value is drift to report
    # by presence only.
    if env_values.get("RULEBOOK_API_KEY", "<missing>") != default_api_key:
        mismatches.append(
            ".env.example RULEBOOK_API_KEY: does not match the config default"
            " (values not printed; the shipped default is empty)"
        )
    return mismatches


def sync_versions(root: Path) -> list[str]:
    """Rewrite the static version files from pyproject.toml; return changed paths."""
    canonical = pyproject_version(root)
    changed: list[str] = []

    package_path = root / "web" / "package.json"
    package_data = json.loads(package_path.read_text(encoding="utf-8"))
    if package_data.get("version") != to_npm_version(canonical):
        package_data["version"] = to_npm_version(canonical)
        package_path.write_text(json.dumps(package_data, indent=2) + "\n", encoding="utf-8")
        changed.append(str(package_path.relative_to(root)))

    manifest_path = root / "word-addin" / "manifest.xml"
    manifest_text = manifest_path.read_text(encoding="utf-8")
    new_manifest_text, count = re.subn(
        r"<Version>[^<]*</Version>",
        f"<Version>{to_office_version(canonical)}</Version>",
        manifest_text,
        count=1,
    )
    if count != 1:
        raise ValueError("No <Version> element found in word-addin/manifest.xml")
    if new_manifest_text != manifest_text:
        manifest_path.write_text(new_manifest_text, encoding="utf-8")
        changed.append(str(manifest_path.relative_to(root)))

    sample_path = root / "examples" / "sample_playbook.yaml"
    sample_text = sample_path.read_text(encoding="utf-8")
    new_sample_text, count = re.subn(
        r'^version:\s*"[^"]+"',
        f'version: "{canonical}"',
        sample_text,
        count=1,
        flags=re.MULTILINE,
    )
    if count != 1:
        raise ValueError("No version line found in examples/sample_playbook.yaml")
    if new_sample_text != sample_text:
        sample_path.write_text(new_sample_text, encoding="utf-8")
        changed.append(str(sample_path.relative_to(root)))
    return changed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--sync",
        action="store_true",
        help="Rewrite web/package.json, word-addin/manifest.xml, and "
        "examples/sample_playbook.yaml from pyproject.toml.",
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=REPO_ROOT,
        help="Repository root (defaults to the parent of scripts/).",
    )
    args = parser.parse_args(argv)
    root: Path = args.root.resolve()
    canonical = pyproject_version(root)
    if args.sync:
        changed = sync_versions(root)
        if changed:
            print(f"Synced versions from pyproject.toml ({canonical}):")
            for path in changed:
                print(f"  updated {path}")
        else:
            print(f"All static versions already match pyproject.toml ({canonical}).")
        print("Reminder: run `uv lock` so uv.lock picks up the package version.")
    mismatches = check_versions(root)
    if mismatches:
        print(f"Version drift detected (canonical pyproject.toml version: {canonical}):")
        for mismatch in mismatches:
            print(f"  - {mismatch}")
        print("Fix: edit pyproject.toml, then run: uv run python scripts/check_versions.py --sync")
        return 1
    print(
        "Version check passed: "
        f"pyproject={canonical}, web={to_npm_version(canonical)}, "
        f"office={to_office_version(canonical)}, sample_playbook={canonical}, "
        ".env.example defaults match config.py."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
