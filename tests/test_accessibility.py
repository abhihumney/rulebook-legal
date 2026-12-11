"""WC-38: the axe accessibility audit and its fixes stay wired up.

The Playwright spec audits the five web routes under the WCAG 2.1 AA
axe tags with the API mocked at the browser network layer, so CI
stays $0 and LLM-free. These guard tests pin the spec, the CI step,
the contrast token, the hidden-step and focus guards in CSS, and the
published target statement in ``docs/accessibility.md``.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent


def _read(relpath: str) -> str:
    return (REPO_ROOT / relpath).read_text(encoding="utf-8")


def _spec() -> str:
    return _read("web/e2e/accessibility.spec.ts")


def _css() -> str:
    return _read("web/src/app/globals.css")


def _relative_luminance(hex_color: str) -> float:
    channels = [int(hex_color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    linear = [
        channel / 12.92 if channel <= 0.03928 else ((channel + 0.055) / 1.055) ** 2.4
        for channel in channels
    ]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def _contrast(foreground: str, background: str) -> float:
    light, dark = sorted(
        (_relative_luminance(foreground), _relative_luminance(background)), reverse=True
    )
    return (light + 0.05) / (dark + 0.05)


def test_axe_is_a_locked_dev_dependency() -> None:
    package = json.loads(_read("web/package.json"))
    assert "@axe-core/playwright" in package["devDependencies"]
    assert "@axe-core/playwright" in _read("web/pnpm-lock.yaml")


def test_spec_audits_the_five_routes_under_wcag_tags() -> None:
    spec = _spec()
    assert "AxeBuilder" in spec
    assert 'withTags(["wcag2a", "wcag2aa"])' in spec
    for route in ('"/"', '"/onboarding"', '"/playbook"', '"/prs"', '"/word"'):
        assert f"page.goto({route})" in spec, route
    # Mocked at the network layer, never a live backend or LLM, and the
    # Office.js script is aborted so the Word route stays deterministic.
    assert "page.route" in spec
    # Regex over spec text (not a URL substring check): the Office.js
    # script route must be aborted deterministically.
    assert re.search(r"appsforoffice\.microsoft\.com/\*\*", spec)
    assert "OPENROUTER" not in spec
    assert "No a11y mock for" in spec


def test_spec_covers_keyboard_file_pickers_and_focus() -> None:
    spec = _spec()
    assert "new review form is keyboard operable without drag and drop" in spec
    assert "onboarding file picker shows a visible focus indicator" in spec
    assert 'section[aria-labelledby="step2-heading"]' in spec
    # The dashboard file input takes real keyboard focus in the spec.
    assert "toBeFocused()" in spec


def test_ci_web_job_runs_the_browser_specs_after_build() -> None:
    workflow = yaml.safe_load(_read(".github/workflows/ci.yml"))
    steps = workflow["jobs"]["web"]["steps"]
    run_commands = [step.get("run", "") for step in steps]
    names = [step.get("name", "") for step in steps]
    assert "pnpm run test:e2e" in run_commands
    assert run_commands.index("pnpm build") < run_commands.index("pnpm run test:e2e")
    assert any("accessibility" in name for name in names)


def test_muted_text_token_meets_aa_contrast_on_app_surfaces() -> None:
    match = re.search(r"--ink-muted:\s+(#[0-9a-f]{6});", _css())
    assert match is not None
    token = match.group(1)
    # Every light surface the muted token sits on in the app: page
    # background, subtle cards and rails, tinted tier and banner fills.
    for surface in ("#ffffff", "#faf9f5", "#f7f5f0", "#f4f2ec", "#eff6ff"):
        assert _contrast(token, surface) >= 4.5, surface


def test_hidden_and_focus_guards_live_in_the_css() -> None:
    css = _css()
    assert "[hidden] {\n  display: none !important;" in css
    assert ":focus-visible {\n  outline: 2.5px solid var(--accent);" in css
    assert ".dropzone input.visually-hidden:focus-visible + label.btn" in css


def test_word_taskpane_brand_is_a_heading() -> None:
    word_page = _read("web/src/app/word/page.tsx")
    assert '<h1 className="brand"' in word_page


def test_accessibility_statement_publishes_measured_scope() -> None:
    text = _read("docs/accessibility.md")
    for needle in (
        "WCAG 2.1 level AA",
        "axe-core",
        "web/e2e/accessibility.spec.ts",
        "/onboarding",
        "/playbook",
        "/prs",
        "/word",
        "#69645e",
        "Office.js cannot run headless",
        "Screen reader",
    ):
        assert needle in text, needle
    assert "\u2014" not in text
    assert "\u2014" not in _spec()
    compatibility = _read("docs/compatibility.md")
    assert "accessibility pass is tracked as" not in compatibility
    assert "(accessibility.md)" in compatibility
