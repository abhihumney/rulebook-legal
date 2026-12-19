"""WC-22: the demo video is hosted, not kept as an in-repo GIF.

The README links the hosted MP4/WebM release assets and embeds only
the small poster frame. These guards keep the large GIF from being
re-committed to the repo tree; git history is deliberately not
rewritten (see the WC-22 note in ``docs/WORLD_CLASS_PLAN.md``).
"""

from __future__ import annotations

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

INLINE_VIDEO = "https://github.com/user-attachments/assets/67961897-ec0a-424c-b2dc-e68510080249"
HOSTED_MP4 = "https://github.com/getrulebook/rulebook-legal/releases/download/v0.3.0-beta.1/demo.mp4"
HOSTED_WEBM = (
    "https://github.com/getrulebook/rulebook-legal/releases/download/v0.3.0-beta.1/demo.webm"
)


def test_demo_gif_not_in_repo_tree() -> None:
    assert not (REPO_ROOT / "docs" / "demo.gif").exists()


def test_demo_poster_is_small_jpeg() -> None:
    poster = REPO_ROOT / "docs" / "demo-poster.jpg"
    data = poster.read_bytes()
    assert data[:2] == b"\xff\xd8"
    assert 0 < len(data) < 200 * 1024


def test_readme_links_hosted_demo_and_poster() -> None:
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    docs_index = (REPO_ROOT / "docs" / "index.md").read_text(encoding="utf-8")
    assert "docs/demo.gif" not in readme
    assert INLINE_VIDEO in readme
    assert HOSTED_MP4 in readme
    assert HOSTED_WEBM in readme
    assert "demo-poster.jpg" in docs_index
