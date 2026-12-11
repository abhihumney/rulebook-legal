"""WC-31: production Word manifest template, generator, and deployment docs.

The checked-in ``word-addin/manifest.xml`` stays the localhost development
manifest. These tests pin the production template (same add-in ID, version
derived from ``pyproject.toml``), the generator CLI in
``scripts/build_word_manifest.py`` against a synthetic ``example.com``
origin, and the admin/AppSource checklist in ``word-addin/README.md``.
Everything runs offline at $0 with no network, Word, or Microsoft account.
"""

from __future__ import annotations

import importlib.util
import struct
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent

NS = {
    "o": "http://schemas.microsoft.com/office/appforoffice/1.1",
    "bt": "http://schemas.microsoft.com/office/officeappbasictypes/1.0",
}

SYNTHETIC_ORIGIN = "https://word.example.com"


def _load_manifest_module():
    spec = importlib.util.spec_from_file_location(
        "build_word_manifest", REPO_ROOT / "scripts" / "build_word_manifest.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _manifest_root(xml_text: str) -> ET.Element:
    return ET.fromstring(xml_text)


def _png_dimensions(path: Path) -> tuple[int, int]:
    raw = path.read_bytes()
    assert raw[:8] == b"\x89PNG\r\n\x1a\n"
    w, h = struct.unpack("!II", raw[16:24])
    return w, h


def test_template_carries_placeholders_and_dev_manifest_stays_localhost() -> None:
    template_text = (REPO_ROOT / "word-addin" / "manifest.production.xml.template").read_text(
        encoding="utf-8"
    )
    _manifest_root(template_text)  # the template itself is well-formed XML
    for token in ("{{RULEBOOK_ORIGIN}}", "{{RULEBOOK_SUPPORT_URL}}", "{{RULEBOOK_VERSION}}"):
        assert token in template_text
    assert "localhost" not in template_text

    dev_root = _manifest_root(
        (REPO_ROOT / "word-addin" / "manifest.xml").read_text(encoding="utf-8")
    )
    src_loc = dev_root.find("o:DefaultSettings/o:SourceLocation", namespaces=NS)
    assert src_loc is not None
    assert src_loc.attrib.get("DefaultValue") == "https://localhost:3443/word"


def test_normalize_origin_accepts_https_and_strips_trailing_slash() -> None:
    module = _load_manifest_module()
    assert module.normalize_origin("https://word.example.com") == SYNTHETIC_ORIGIN
    assert module.normalize_origin("https://word.example.com/") == SYNTHETIC_ORIGIN
    assert module.normalize_origin("https://word.example.com:8443/") == (
        "https://word.example.com:8443"
    )


@pytest.mark.parametrize(
    "bad_origin",
    [
        "http://word.example.com",
        "https://localhost:3443",
        "https://127.0.0.1:3443",
        "https://word.local",
        "https://word.example.com/word",
        "https://word.example.com?next=/word",
        "https://word.example.com#section",
        "https://user:pass@word.example.com",
        "word.example.com",
    ],
)
def test_normalize_origin_rejects_non_production_origins(bad_origin: str) -> None:
    module = _load_manifest_module()
    with pytest.raises(ValueError):
        module.normalize_origin(bad_origin)


def test_normalize_support_url_defaults_to_taskpane_and_validates() -> None:
    module = _load_manifest_module()
    assert module.normalize_support_url(None, SYNTHETIC_ORIGIN) == f"{SYNTHETIC_ORIGIN}/word"
    assert (
        module.normalize_support_url("https://word.example.com/support", SYNTHETIC_ORIGIN)
        == "https://word.example.com/support"
    )
    with pytest.raises(ValueError, match="absolute https"):
        module.normalize_support_url("http://word.example.com/support", SYNTHETIC_ORIGIN)
    with pytest.raises(ValueError, match="Localhost"):
        module.normalize_support_url("https://localhost:3443/word", SYNTHETIC_ORIGIN)


def test_build_manifest_for_synthetic_origin() -> None:
    module = _load_manifest_module()
    rendered = module.build_manifest(REPO_ROOT, SYNTHETIC_ORIGIN)
    root = _manifest_root(rendered)

    assert "{{" not in rendered
    assert "localhost" not in rendered.lower()

    dev_root = _manifest_root(
        (REPO_ROOT / "word-addin" / "manifest.xml").read_text(encoding="utf-8")
    )
    # The add-in ID is the identity: production must keep the dev GUID.
    assert root.findtext("o:Id", default="", namespaces=NS) == dev_root.findtext(
        "o:Id", default="", namespaces=NS
    )
    expected_version = module.to_office_version(module.pyproject_version(REPO_ROOT))
    assert root.findtext("o:Version", default="", namespaces=NS) == expected_version

    icon_url = root.find("o:IconUrl", namespaces=NS)
    assert icon_url is not None
    assert icon_url.attrib.get("DefaultValue") == f"{SYNTHETIC_ORIGIN}/word-icons/icon-32.png"
    high_res = root.find("o:HighResolutionIconUrl", namespaces=NS)
    assert high_res is not None
    assert high_res.attrib.get("DefaultValue") == f"{SYNTHETIC_ORIGIN}/word-icons/icon-64.png"
    support = root.find("o:SupportUrl", namespaces=NS)
    assert support is not None
    assert support.attrib.get("DefaultValue") == f"{SYNTHETIC_ORIGIN}/word"

    app_domain = root.find("o:AppDomains/o:AppDomain", namespaces=NS)
    assert app_domain is not None
    assert app_domain.text == SYNTHETIC_ORIGIN

    src_loc = root.find("o:DefaultSettings/o:SourceLocation", namespaces=NS)
    assert src_loc is not None
    assert src_loc.attrib.get("DefaultValue") == f"{SYNTHETIC_ORIGIN}/word"

    image_urls = [
        el.attrib.get("DefaultValue", "")
        for el in root.findall(".//bt:Images/bt:Image", namespaces=NS)
    ]
    assert all(url.startswith(f"{SYNTHETIC_ORIGIN}/word-icons/") for url in image_urls)
    for size in (16, 32, 64, 80):
        icon_file = REPO_ROOT / "web" / "public" / "word-icons" / f"icon-{size}.png"
        assert _png_dimensions(icon_file) == (size, size)


def test_build_manifest_support_url_override() -> None:
    module = _load_manifest_module()
    rendered = module.build_manifest(
        REPO_ROOT, SYNTHETIC_ORIGIN, "https://word.example.com/support"
    )
    support = _manifest_root(rendered).find("o:SupportUrl", namespaces=NS)
    assert support is not None
    assert support.attrib.get("DefaultValue") == "https://word.example.com/support"


def test_render_manifest_rejects_template_without_token() -> None:
    module = _load_manifest_module()
    with pytest.raises(ValueError, match="placeholder"):
        module.render_manifest(
            "<OfficeApp />",
            origin=SYNTHETIC_ORIGIN,
            support_url=f"{SYNTHETIC_ORIGIN}/word",
            version="0.0.0.0",
        )


def test_cli_writes_output_file(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    module = _load_manifest_module()
    out = tmp_path / "manifest.production.xml"
    exit_code = module.main(
        ["--origin", SYNTHETIC_ORIGIN, "--support-url", "https://word.example.com/support"]
        + ["--output", str(out)]
    )
    assert exit_code == 0
    rendered = out.read_text(encoding="utf-8")
    _manifest_root(rendered)
    assert SYNTHETIC_ORIGIN in rendered
    assert "https://word.example.com/support" in rendered
    captured = capsys.readouterr()
    assert f"origin={SYNTHETIC_ORIGIN}" in captured.out
    assert "wrote=" in captured.out


def test_cli_prints_to_stdout_without_output(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    module = _load_manifest_module()
    assert module.main(["--origin", SYNTHETIC_ORIGIN]) == 0
    _manifest_root(capsys.readouterr().out)


def test_cli_rejects_localhost_origin_and_writes_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture
) -> None:
    module = _load_manifest_module()
    out = tmp_path / "manifest.production.xml"
    exit_code = module.main(["--origin", "https://localhost:3443", "--output", str(out)])
    assert exit_code == 1
    assert not out.exists()
    assert "Localhost" in capsys.readouterr().err


def test_generated_manifest_path_is_gitignored() -> None:
    gitignore = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8")
    assert "word-addin/manifest.production.xml" in gitignore


def test_word_addin_readme_covers_production_admin_and_appsource_paths() -> None:
    readme = (REPO_ROOT / "word-addin" / "README.md").read_text(encoding="utf-8")
    required = [
        "scripts/build_word_manifest.py",
        "--origin https://word.example.com",
        "RULEBOOK_WEB_ORIGINS",
        "Integrated apps",
        "Deploy Add-in",
        "Specific users/groups",
        "Partner Center",
        "Maintainer action (login)",
        "Maintainer action (domain)",
        "Commercial marketplace certification policies",
        "icon-64.png",
    ]
    for phrase in required:
        assert phrase in readme, f"word-addin/README.md is missing: {phrase}"
    assert "wc-31" in readme.lower()
    # Relative links in the doc resolve to tracked files.
    assert (REPO_ROOT / "docs" / "PRIVACY_AND_SECURITY.md").exists()
    assert "docs/PRIVACY_AND_SECURITY.md" in readme
