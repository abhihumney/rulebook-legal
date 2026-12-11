"""WC-21 release notes generation and tag validation for Rulebook.

Used by ``.github/workflows/release.yml`` on tag push (publishing) and on
manual ``workflow_dispatch`` (dry run). The single source of truth for the
version is ``[project] version`` in ``pyproject.toml`` (WC-02); the expected
tag is ``v`` plus the npm-form version derived by
``scripts/check_versions.py`` (for example package ``0.2.0b1`` tags as
``v0.2.0-beta.1``), per ``docs/RELEASING.md``. The one grandfathered alias
is the already-published ``v0.2.0-beta`` tag for package ``0.2.0b0``,
which omits the trailing ``.0`` and must never be moved or recreated.

Usage:
    uv run python scripts/release_notes.py --expected-tag
    uv run python scripts/release_notes.py --tag v0.2.0-beta.1 --out release-notes.md

The second form validates the tag against ``pyproject.toml``, extracts the
matching ``CHANGELOG.md`` section, writes the release notes file, and
prints ``pep440=`` / ``npm=`` / ``prerelease=`` lines on stdout (suitable
for appending to ``$GITHUB_OUTPUT`` in a workflow step). It exits 1 when
the tag does not match the package version or when the changelog has no
section for the version, so a release cannot publish mismatched notes.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

from check_versions import _parse_pep440, pyproject_version, to_npm_version  # noqa: E402

# Published tags are never moved (docs/RELEASING.md). This maps a PEP 440
# package version to its one grandfathered tag alias that does not follow
# the ``v`` plus npm-form rule.
GRANDFATHERED_TAGS: dict[str, str] = {"0.2.0b0": "v0.2.0-beta"}

_KNOWN_LIMITATIONS = """\
## Known limitations

- Pre-1.0: the API has no built-in authentication by default and must
  stay on localhost (127.0.0.1) or a private network, unless
  RULEBOOK_API_KEY is set (WC-33 shared key, not per-user auth; in
  the shipped Compose stack the web server injects the same
  server-side value upstream, WC-53) or an authenticated reverse
  proxy is in front of it.
- The Word add-in manifest checked into this repository points at
  https://localhost:3443 and is a development/sideload path; a
  production manifest is generated from the WC-31 template against a
  maintainer HTTPS domain (see word-addin/README.md).
- The base Python install is CLI-first: the `web` and `drive` extras
  are optional (see the README quickstart).
"""


def expected_tag(pep440_version: str) -> str:
    """Return the canonical tag for a package version: ``v`` + npm form."""
    return f"v{to_npm_version(pep440_version)}"


def accepted_tags(pep440_version: str) -> set[str]:
    """Return every tag allowed for a package version (canonical + grandfathered)."""
    tags = {expected_tag(pep440_version)}
    grandfathered = GRANDFATHERED_TAGS.get(pep440_version)
    if grandfathered is not None:
        tags.add(grandfathered)
    return tags


def is_prerelease(pep440_version: str) -> bool:
    """Return True when the PEP 440 version carries an a/b/rc prerelease part."""
    _core, pre_label, _pre_num = _parse_pep440(pep440_version)
    return pre_label is not None


def extract_changelog_section(changelog_text: str, npm_version: str) -> str:
    """Return the ``## [<npm_version>]`` section, up to the next ``## `` heading.

    Raises ValueError when no such section exists, so the release workflow
    fails instead of publishing empty or wrong notes.
    """
    heading = f"## [{npm_version}]"
    lines = changelog_text.splitlines()
    start: int | None = None
    for index, line in enumerate(lines):
        if line.startswith(heading):
            start = index
            break
    if start is None:
        raise ValueError(f"No changelog section found for version {npm_version!r}")
    end = len(lines)
    for index in range(start + 1, len(lines)):
        if lines[index].startswith("## "):
            end = index
            break
    section = "\n".join(lines[start:end]).strip()
    if not section:
        raise ValueError(f"Changelog section for version {npm_version!r} is empty")
    return section


def build_release_notes(tag: str, pep440_version: str, changelog_text: str) -> str:
    """Build the GitHub Release body for a validated tag from the changelog."""
    section = extract_changelog_section(changelog_text, to_npm_version(pep440_version))
    return (
        f"# Rulebook {tag}\n"
        f"\n"
        f"Package version `{pep440_version}` (npm form "
        f"`{to_npm_version(pep440_version)}`). "
        f"See `docs/RELEASING.md` for the version scheme and known "
        f"limitations.\n"
        f"\n"
        f"{section}\n"
        f"\n"
        f"{_KNOWN_LIMITATIONS}"
        f"\n"
        f"## Assets\n"
        f"\n"
        f"- Wheel and source distribution built with `uv build`, plus\n"
        f"  `checksums-sha256.txt` covering both files. The same\n"
        f"  distributions are published to PyPI as `rulebook-legal`\n"
        f"  (WC-29) on automated tag releases.\n"
        f"- Docker images are published to GHCR for automated release\n"
        f"  runs (see `docs/RELEASING.md` for the image names).\n"
        f"- Signed-release assets (WC-41): `provenance.bundle.json`\n"
        f"  (SLSA provenance for the distributions), CycloneDX SBOMs\n"
        f"  under `sbom/*.cyclonedx.json` (Python dependencies and\n"
        f"  both container images), registry SLSA attestations and\n"
        f"  keyless cosign signatures on both GHCR image digests,\n"
        f"  and PEP 740 attestations on the PyPI distributions.\n"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--tag",
        help="Tag to validate and generate notes for, for example v0.2.0-beta.1.",
    )
    parser.add_argument(
        "--expected-tag",
        action="store_true",
        help="Print the canonical tag derived from pyproject.toml and exit.",
    )
    parser.add_argument(
        "--out",
        type=Path,
        help="Write the release notes markdown to this path.",
    )
    parser.add_argument(
        "--changelog",
        type=Path,
        default=REPO_ROOT / "CHANGELOG.md",
        help="Changelog to extract the version section from.",
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=REPO_ROOT,
        help="Repository root (defaults to the parent of scripts/).",
    )
    args = parser.parse_args(argv)
    root: Path = args.root.resolve()
    pep440 = pyproject_version(root)

    if args.expected_tag:
        print(expected_tag(pep440))
        return 0

    if not args.tag:
        parser.error("--tag is required unless --expected-tag is given")

    if args.tag not in accepted_tags(pep440):
        print(
            f"Tag {args.tag!r} does not match package version {pep440!r}; "
            f"expected one of {sorted(accepted_tags(pep440))}. "
            "Bump [project] version in pyproject.toml (see docs/RELEASING.md) "
            "or fix the tag name; published tags are never moved.",
            file=sys.stderr,
        )
        return 1

    changelog_text = args.changelog.read_text(encoding="utf-8")
    try:
        notes = build_release_notes(args.tag, pep440, changelog_text)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 1

    if args.out is not None:
        args.out.write_text(notes, encoding="utf-8")
    print(f"pep440={pep440}")
    print(f"npm={to_npm_version(pep440)}")
    print(f"prerelease={'true' if is_prerelease(pep440) else 'false'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
