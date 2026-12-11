"""WC-31 production Word add-in manifest generator for Rulebook.

The checked-in ``word-addin/manifest.xml`` is the development manifest: it
points at ``https://localhost:3443`` (the local HTTPS proxy) and stays the
sideload path for local work. This script renders the production manifest
from ``word-addin/manifest.production.xml.template`` for a hosted pilot
instead:

- ``{{RULEBOOK_ORIGIN}}`` becomes the one HTTPS origin serving the web app
  (the ``/word`` taskpane and the ``/word-icons/`` images). Localhost and
  plain ``http://`` origins are rejected, as are origins carrying a path,
  query, fragment, or credentials.
- ``{{RULEBOOK_SUPPORT_URL}}`` becomes the support URL shown in the add-in
  information pane (defaults to ``<origin>/word``, matching the development
  manifest; pass a public support page for a Marketplace submission).
- ``{{RULEBOOK_VERSION}}`` becomes the four-part Office version derived
  from ``[project] version`` in ``pyproject.toml`` (WC-02, via
  ``scripts/check_versions.py``), so a version bump plus regeneration is
  the whole update procedure.

The add-in ``<Id>`` is deliberately not parameterized: the template carries
the same GUID as the development manifest, and that GUID must never change
for a published add-in (Word and Microsoft Marketplace treat it as the
add-in identity). The generated file is a deployment artifact (usually
hosted at a stable HTTPS URL or uploaded to the Microsoft 365 admin
center), so the default output name is gitignored; see the production
section of ``word-addin/README.md`` for the deployment and AppSource
checklists. Generating a manifest against a synthetic origin such as
``https://word.example.com`` is a $0 smoke test and spends nothing.

Usage:
    uv run python scripts/build_word_manifest.py \\
        --origin https://word.example.com \\
        --output word-addin/manifest.production.xml
    uv run python scripts/build_word_manifest.py \\
        --origin https://word.example.com --support-url https://word.example.com/support

Without ``--output`` the rendered manifest is printed to stdout. Invalid
input exits 1 and writes nothing.
"""

from __future__ import annotations

import argparse
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import urlparse
from xml.sax.saxutils import escape

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

from check_versions import pyproject_version, to_office_version  # noqa: E402

TEMPLATE_RELATIVE_PATH = Path("word-addin") / "manifest.production.xml.template"
ORIGIN_TOKEN = "{{RULEBOOK_ORIGIN}}"
SUPPORT_URL_TOKEN = "{{RULEBOOK_SUPPORT_URL}}"
VERSION_TOKEN = "{{RULEBOOK_VERSION}}"

_LOCAL_HOSTNAMES = {"localhost", "127.0.0.1", "::1"}


def _check_hostname(hostname: str | None, value: str) -> str:
    if not hostname:
        raise ValueError(f"URL has no host: {value!r}")
    lowered = hostname.lower()
    if lowered in _LOCAL_HOSTNAMES or lowered.endswith(".local"):
        raise ValueError(
            f"Localhost URL {value!r} is the development path, not a production origin; "
            "word-addin/manifest.xml already covers local development."
        )
    return hostname


def normalize_origin(value: str) -> str:
    """Validate and normalize a production origin to ``https://host[:port]``."""
    text = value.strip()
    parsed = urlparse(text)
    if parsed.scheme != "https":
        raise ValueError(f"Production origin must use https://, got {value!r}")
    if parsed.username or parsed.password:
        raise ValueError(f"Production origin must not carry credentials: {value!r}")
    if parsed.query or parsed.fragment:
        raise ValueError(f"Production origin must not carry a query or fragment: {value!r}")
    if parsed.path not in ("", "/"):
        raise ValueError(
            f"Production origin must be an origin only (no path), got {value!r}; "
            "pass the scheme and host, for example https://word.example.com."
        )
    _check_hostname(parsed.hostname, value)
    if not parsed.netloc:
        raise ValueError(f"Production origin has no host: {value!r}")
    return f"https://{parsed.netloc}"


def normalize_support_url(value: str | None, origin: str) -> str:
    """Return the support URL, defaulting to ``<origin>/word`` like the dev manifest."""
    if value is None:
        return f"{origin}/word"
    text = value.strip()
    parsed = urlparse(text)
    if parsed.scheme != "https" or not parsed.netloc:
        raise ValueError(f"Support URL must be an absolute https:// URL, got {value!r}")
    if parsed.username or parsed.password or parsed.fragment:
        raise ValueError(f"Support URL must not carry credentials or a fragment: {value!r}")
    _check_hostname(parsed.hostname, value)
    return text


def render_manifest(template_text: str, *, origin: str, support_url: str, version: str) -> str:
    """Substitute the three template tokens and verify the result parses as XML."""
    replacements = {
        ORIGIN_TOKEN: escape(origin, {'"': "&quot;"}),
        SUPPORT_URL_TOKEN: escape(support_url, {'"': "&quot;"}),
        VERSION_TOKEN: escape(version, {'"': "&quot;"}),
    }
    rendered = template_text
    for token, replacement in replacements.items():
        if token not in rendered:
            raise ValueError(f"Template is missing the {token} placeholder")
        rendered = rendered.replace(token, replacement)
    if "{{" in rendered:
        raise ValueError("Rendered manifest still contains an unsubstituted placeholder")
    if "localhost" in rendered.lower():
        raise ValueError("Rendered production manifest still references localhost")
    try:
        ET.fromstring(rendered)
    except ET.ParseError as exc:
        raise ValueError(f"Rendered manifest is not well-formed XML: {exc}") from exc
    return rendered


def build_manifest(root: Path, origin: str, support_url: str | None = None) -> str:
    """Render the production manifest for ``root`` at the given origin."""
    normalized_origin = normalize_origin(origin)
    normalized_support = normalize_support_url(support_url, normalized_origin)
    template_text = (root / TEMPLATE_RELATIVE_PATH).read_text(encoding="utf-8")
    version = to_office_version(pyproject_version(root))
    return render_manifest(
        template_text, origin=normalized_origin, support_url=normalized_support, version=version
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--origin",
        required=True,
        help="Production HTTPS origin serving /word and /word-icons/, "
        "for example https://word.example.com.",
    )
    parser.add_argument(
        "--support-url",
        help="Public support URL for the manifest SupportUrl element (defaults to <origin>/word).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        help="Write the rendered manifest to this path instead of stdout.",
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=REPO_ROOT,
        help="Repository root (defaults to the parent of scripts/).",
    )
    args = parser.parse_args(argv)
    root: Path = args.root.resolve()
    try:
        manifest_text = build_manifest(root, args.origin, args.support_url)
    except (ValueError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    if args.output is not None:
        try:
            args.output.write_text(manifest_text, encoding="utf-8")
        except OSError as exc:
            print(str(exc), file=sys.stderr)
            return 1
        print(f"origin={normalize_origin(args.origin)}")
        print(f"version={to_office_version(pyproject_version(root))}")
        print(f"wrote={args.output}")
    else:
        sys.stdout.write(manifest_text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
