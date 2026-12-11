"""WC-41: signed releases, SLSA provenance, cosign, and SBOM guards.

Static checks parse ``.github/workflows/release.yml`` as data. The two
functional checks stay at $0: the signed-tag gate script is executed
against throwaway git repos (unsigned and SSH-signed tags), and the
Python SBOM command from the workflow is run locally against the
committed lockfile. No network access and no live GitHub, GHCR, or
PyPI calls, so the suite stays $0.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ".github/workflows/release.yml"

SHA_RE = re.compile(r"[0-9a-f]{40}")


def _read(path: str) -> str:
    return (REPO_ROOT / path).read_text(encoding="utf-8")


def _steps() -> list[dict]:
    workflow = yaml.safe_load(_read(WORKFLOW))
    return workflow["jobs"]["release"]["steps"]


def _by_name() -> dict[str, dict]:
    return {step["name"]: step for step in _steps() if "name" in step}


def test_release_job_has_id_token_for_attestations_and_cosign() -> None:
    workflow = yaml.safe_load(_read(WORKFLOW))
    assert workflow["permissions"] == {"contents": "read"}
    job = workflow["jobs"]["release"]
    assert job["permissions"] == {
        "contents": "write",
        "packages": "write",
        "id-token": "write",
        "attestations": "write",
    }


def test_signed_tag_gate_is_push_only_and_checks_annotated_signed_tags() -> None:
    step = _by_name()["Verify signed annotated tag (WC-41)"]
    assert step["if"] == "github.event_name == 'push'"
    run = step["run"]
    assert 'git cat-file -t "refs/tags/$TAG"' in run
    assert "-----BEGIN (PGP|SSH) SIGNATURE-----" in run
    assert "git tag -s" in run
    assert "exit 1" in run


def _git_gate_script() -> str:
    return _by_name()["Verify signed annotated tag (WC-41)"]["run"]


def _run_git(repo: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", *args],
        cwd=repo,
        capture_output=True,
        text=True,
        check=check,
        timeout=60,
    )


def _make_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    _run_git(repo, "init", "-q", "-b", "main")
    _run_git(repo, "config", "user.name", "Synthetic Tester")
    _run_git(repo, "config", "user.email", "synthetic@example.invalid")
    (repo / "file.txt").write_text("synthetic\n", encoding="utf-8")
    _run_git(repo, "add", "file.txt")
    _run_git(repo, "commit", "-q", "-m", "synthetic")
    return repo


def _run_gate(repo: Path, tag: str) -> subprocess.CompletedProcess:
    env = {**os.environ, "TAG": tag}
    return subprocess.run(
        ["bash", "-c", _git_gate_script()],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )


def test_tag_gate_rejects_lightweight_and_unsigned_tags(tmp_path: Path) -> None:
    if shutil.which("git") is None or shutil.which("bash") is None:
        pytest.skip("git and bash are required for the gate fixture")
    repo = _make_repo(tmp_path)
    _run_git(repo, "tag", "v-light")
    lightweight = _run_gate(repo, "v-light")
    assert lightweight.returncode == 1
    assert "not an annotated tag" in lightweight.stdout

    _run_git(repo, "tag", "-a", "v-unsigned", "-m", "unsigned")
    unsigned = _run_gate(repo, "v-unsigned")
    assert unsigned.returncode == 1
    assert "no PGP or SSH signature" in unsigned.stdout


def test_tag_gate_accepts_ssh_signed_tag(tmp_path: Path) -> None:
    if shutil.which("git") is None or shutil.which("bash") is None:
        pytest.skip("git and bash are required for the gate fixture")
    if shutil.which("ssh-keygen") is None:
        pytest.skip("ssh-keygen is required to mint the synthetic signing key")
    repo = _make_repo(tmp_path)
    key = tmp_path / "synthetic_key"
    subprocess.run(
        ["ssh-keygen", "-t", "ed25519", "-N", "", "-f", str(key), "-q"],
        check=True,
        timeout=60,
    )
    _run_git(repo, "config", "gpg.format", "ssh")
    _run_git(repo, "config", "user.signingkey", str(key) + ".pub")
    signed = _run_git(repo, "tag", "-s", "v-signed", "-m", "signed", check=False)
    if signed.returncode != 0:
        pytest.skip(f"git SSH tag signing unavailable here: {signed.stderr.strip()}")
    result = _run_gate(repo, "v-signed")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "carries a signature block" in result.stdout


def test_python_sbom_step_uses_uv_cyclonedx_for_shipped_extras() -> None:
    step = _by_name()["Generate Python SBOM (CycloneDX via uv export)"]
    run = step["run"]
    assert "uv export --frozen --extra drive --extra web" in run
    assert "--no-emit-project --no-dev" in run
    assert "--format cyclonedx1.5" in run
    assert "sbom/rulebook-legal-$PEP440.cyclonedx.json" in run


def test_python_sbom_command_produces_valid_local_sbom(tmp_path: Path) -> None:
    if shutil.which("uv") is None:
        pytest.skip("uv is required to generate the SBOM")
    out = tmp_path / "rulebook-legal-local.cyclonedx.json"
    result = subprocess.run(
        [
            "uv",
            "export",
            "--frozen",
            "--extra",
            "drive",
            "--extra",
            "web",
            "--no-emit-project",
            "--no-dev",
            "--preview-features",
            "sbom-export",
            "--format",
            "cyclonedx1.5",
            "--output-file",
            str(out),
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=180,
    )
    assert result.returncode == 0, result.stderr
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["bomFormat"] == "CycloneDX"
    assert data["specVersion"] == "1.5"
    names = {component["name"] for component in data["components"]}
    assert len(names) >= 40
    assert "fastapi" in names
    # Dev/docs extras are maintainer tooling, not shipped artifacts.
    assert "pytest" not in names
    assert "mkdocs-material" not in names


def test_image_sbom_steps_use_syft_via_pinned_sbom_action() -> None:
    by_name = _by_name()
    for name, image_dir, env_image in [
        ("Generate backend image SBOM (WC-41)", "rulebook-backend", "GHCR_BACKEND_IMAGE"),
        ("Generate web image SBOM (WC-41)", "rulebook-web", "GHCR_WEB_IMAGE"),
    ]:
        step = by_name[name]
        uses = step["uses"]
        assert uses.startswith("anchore/sbom-action@")
        assert SHA_RE.fullmatch(uses.rsplit("@", 1)[-1])
        assert f"{image_dir}-" in step["with"]["output-file"]
        assert step["with"]["output-file"].endswith(".cyclonedx.json")
        assert env_image in step["with"]["image"]
        assert step["with"]["format"] == "cyclonedx-json"
        assert step["with"]["upload-artifact"] == "false"
        assert step["with"]["upload-release-assets"] == "false"
        # Dry runs must produce the SBOMs, so no push-only condition.
        assert "if" not in step


def test_distribution_and_image_provenance_steps_are_wired() -> None:
    by_name = _by_name()
    attest_dist = by_name["Attest build provenance for distributions (WC-41)"]
    assert attest_dist["uses"].startswith("actions/attest-build-provenance@")
    assert SHA_RE.fullmatch(attest_dist["uses"].rsplit("@", 1)[-1])
    assert attest_dist["with"]["subject-path"] == "dist/*"
    assert "if" not in attest_dist

    copy_step = by_name["Copy distribution provenance bundle (WC-41)"]
    assert "provenance.bundle.json" in copy_step["run"]
    assert "bundle-path" in copy_step["env"]["BUNDLE"]

    for name, image_env, digest_key in [
        (
            "Attest backend image provenance (WC-41)",
            "GHCR_BACKEND_IMAGE",
            "backend_digest",
        ),
        ("Attest web image provenance (WC-41)", "GHCR_WEB_IMAGE", "web_digest"),
    ]:
        step = by_name[name]
        assert step["if"] == "github.event_name == 'push'"
        assert step["with"]["push-to-registry"] is True
        assert image_env in step["with"]["subject-name"]
        assert f"steps.push-images.outputs.{digest_key}" in step["with"]["subject-digest"]


def test_push_step_records_both_image_digests() -> None:
    step = _by_name()["Push Docker images to GHCR"]
    assert step["id"] == "push-images"
    assert step["if"] == "github.event_name == 'push'"
    run = step["run"]
    assert "backend_digest=" in run
    assert "web_digest=" in run
    assert "digest: sha256:" in run


def test_cosign_steps_sign_pushed_digests_keylessly() -> None:
    by_name = _by_name()
    installer = by_name["Install cosign (WC-41)"]
    assert installer["uses"].startswith("sigstore/cosign-installer@")
    assert SHA_RE.fullmatch(installer["uses"].rsplit("@", 1)[-1])
    assert installer["if"] == "github.event_name == 'push'"
    sign = by_name["Sign GHCR images with cosign (WC-41)"]
    assert sign["if"] == "github.event_name == 'push'"
    assert "cosign sign --yes" in sign["run"]
    assert "backend_digest" in sign["env"]["BACKEND_DIGEST"]
    assert "web_digest" in sign["env"]["WEB_DIGEST"]
    # Ordering: install and sign run after the push step.
    names = [step.get("name") for step in _steps()]
    assert names.index("Push Docker images to GHCR") < names.index("Install cosign (WC-41)")
    assert names.index("Install cosign (WC-41)") < names.index(
        "Sign GHCR images with cosign (WC-41)"
    )


def test_release_assets_and_artifacts_include_sbom_and_provenance() -> None:
    by_name = _by_name()
    upload = by_name["Upload release artifacts"]
    assert "sbom/" in upload["with"]["path"]
    create = by_name["Create GitHub Release and upload assets"]
    run = create["run"]
    assert "dist/provenance.bundle.json" in run
    assert "sbom/*.cyclonedx.json" in run
    assert "dist/checksums-sha256.txt" in run


def test_pypi_publish_jobs_enable_pep740_attestations() -> None:
    workflow = yaml.safe_load(_read(WORKFLOW))
    for job_name in ("publish-pypi", "publish-testpypi"):
        job = workflow["jobs"][job_name]
        assert job["permissions"]["id-token"] == "write"
        publish = [
            step for step in job["steps"] if "gh-action-pypi-publish" in step.get("uses", "")
        ]
        assert len(publish) == 1
        assert publish[0]["with"]["attestations"] is True


def test_all_wc41_actions_are_pinned_by_full_sha_with_version_comments() -> None:
    text = _read(WORKFLOW)
    for uses in [step["uses"] for step in _steps() if "uses" in step]:
        ref = uses.rsplit("@", 1)[-1]
        assert SHA_RE.fullmatch(ref), uses
        assert re.search(rf"{re.escape(ref)} # v\d+\.\d+\.\d+", text), uses


def test_releasing_doc_covers_signing_provenance_and_verification() -> None:
    text = _read("docs/RELEASING.md")
    assert "git tag -s" in text
    assert "git verify-tag" in text
    assert "provenance.bundle.json" in text
    assert ".cyclonedx.json" in text
    assert "gh attestation verify" in text
    assert "cosign verify" in text
    assert "PEP 740" in text


def test_wc41_files_have_no_em_dash() -> None:
    for path in (WORKFLOW, "docs/RELEASING.md", "CHANGELOG.md"):
        assert "\u2014" not in _read(path), path
