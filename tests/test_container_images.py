"""WC-30: container images are pinned by digest and run as non-root.

Both Dockerfiles pin every base image by ``@sha256:`` digest (no floating
``:latest``), the runtime stages set a non-root ``USER``, and ``web/`` has
its own ``.dockerignore`` so the builder stage's ``COPY . .`` cannot smuggle
host ``node_modules`` or ``.next`` build output into the image. The compose
Word-proxy certificate volume mounts under the ``node`` user's home, which
is where the proxy script writes certs when it runs as that user.
"""

from __future__ import annotations

import re
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
DIGEST_RE = re.compile(r"@sha256:[0-9a-f]{64}$")
FROM_RE = re.compile(r"^FROM\s+(\S+)", re.MULTILINE)
USER_RE = re.compile(r"^USER\s+(\S+)", re.MULTILINE)


def _read(relpath: str) -> str:
    return (REPO_ROOT / relpath).read_text(encoding="utf-8")


def test_every_base_image_pinned_by_digest() -> None:
    for relpath in ("Dockerfile", "web/Dockerfile"):
        refs = FROM_RE.findall(_read(relpath))
        assert refs, relpath
        for ref in refs:
            image = ref.split(" AS ")[0]
            assert DIGEST_RE.search(image), f"{relpath}: unpinned base image {ref!r}"
        assert ":latest" not in _read(relpath), relpath


def test_runtime_stages_run_as_non_root() -> None:
    backend = _read("Dockerfile")
    assert USER_RE.findall(backend) == ["rulebook"]
    assert "useradd" in backend and "10001" in backend
    assert "chown -R rulebook:rulebook /app /data" in backend

    web = _read("web/Dockerfile")
    users = USER_RE.findall(web)
    assert users and users[-1] == "node"
    assert users[-1] not in {"root", "0"}


def test_web_dockerignore_excludes_host_artifacts() -> None:
    entries = {
        line.strip().rstrip("/")
        for line in _read("web/.dockerignore").splitlines()
        if line.strip() and not line.strip().startswith("#")
    }
    assert "node_modules" in entries
    assert ".next" in entries


def test_compose_word_certs_volume_under_node_home() -> None:
    compose = yaml.safe_load(_read("docker-compose.yml"))
    volumes = compose["services"]["word-proxy"]["volumes"]
    assert any(str(volume).endswith(":/home/node/.rulebook-word-certs") for volume in volumes)
    assert not any("/root/" in str(volume) for volume in volumes)
