# Releasing Rulebook

How to cut a Rulebook release: bump versions, verify, merge, tag, and
publish. This is the manual checklist (WC-20). Pushing the tag
triggers `.github/workflows/release.yml` (WC-21), which builds the
distributions, pushes both Docker images to GHCR, creates the
GitHub Release, and publishes the same wheel and sdist to PyPI as
`rulebook-legal` through trusted publishing (WC-29). Since WC-41 the
tag must be annotated and signed, the workflow generates SLSA
provenance for the distributions and both images, signs both image
digests keylessly with cosign, attaches CycloneDX SBOMs to the
Release, and enables PEP 740 attestations on the PyPI publish jobs.
Steps that only a logged-in maintainer can do are listed explicitly
at the end.

Read `docs/WORLD_CLASS_PLAN.md` Phase 4 (per-release checklist)
alongside this file. That section is copied into each release pull
request and ticked there.

## 1. Version scheme and tag naming

The single source of truth is `[project] version` in `pyproject.toml`
(PEP 440, for example `0.2.0b0`). Everything else is derived from it,
either at runtime or by `scripts/check_versions.py` (WC-02). Do not
hand-edit the derived files.

| Package version (`pyproject.toml`) | `web/package.json` | `word-addin/manifest.xml` | Git tag | GitHub Release pre-release |
| :--- | :--- | :--- | :--- | :--- |
| `0.2.0b0` | `0.2.0-beta.0` | `0.2.0.0` | `v0.2.0-beta` (existing tag, see note) | Yes |
| `0.2.0b1` | `0.2.0-beta.1` | `0.2.0.1` | `v0.2.0-beta.1` | Yes |
| `0.2.0rc1` | `0.2.0-rc.1` | `0.2.0.1` | `v0.2.0-rc.1` | Yes |
| `0.2.0` | `0.2.0` | `0.2.0.0` | `v0.2.0` | No |
| `0.3.0a1` | `0.3.0-alpha.1` | `0.3.0.1` | `v0.3.0-alpha.1` | Yes |

Tag rules:

- Tags are annotated, signed, and named `v` plus the npm-form version
  (for example `v0.2.0-beta.1`), except for the one-tag grandfathered
  case below. The release workflow enforces this on a tag push
  (WC-41): it fails before publishing anything when the tag object
  is lightweight or carries no PGP or SSH signature block. Create
  tags with `git tag -s` (step 10), never a lightweight `git tag`.
- The existing `v0.2.0-beta` tag corresponds to package `0.2.0b0` but
  omits the trailing `.0`. It is already published, so it stays as
  is. Do not move, delete, or recreate it. A published tag is never
  reused for different code: if a release needs fixing, bump the
  version and tag again.
- Office manifest versions are four-part numeric. The prerelease
  number becomes the fourth part, and a final release uses `.0`, so
  `0.2.0b0` and `0.2.0` both map to manifest `0.2.0.0`. That is a
  Word platform constraint, not drift.
- Beta and release-candidate tags get a GitHub Release marked as a
  pre-release. Final tags do not.

## 2. Version bump checklist (every file from WC-02)

Edit exactly one version by hand, then sync the rest:

| File | How it gets the new version |
| :--- | :--- |
| `pyproject.toml` | Manual edit: `[project] version` only. This is the only hand-edited version string. |
| `web/package.json` | Automatic: rewritten by `scripts/check_versions.py --sync` |
| `word-addin/manifest.xml` | Automatic: rewritten by `--sync` |
| `examples/sample_playbook.yaml` | Automatic: rewritten by `--sync` (stamps the shipped example playbook) |
| `uv.lock` | Automatic: run `uv lock` after `--sync` so the lockfile records the new package version |
| `src/rulebook/__init__.py` (`rulebook.__version__`) | No edit: read from installed package metadata, with a `pyproject.toml` source-tree fallback |
| CLI `--version`, FastAPI app version, default `Playbook.version` stamp | No edit: all read the package version at runtime |

Two adjacent checks ride along with `--sync`:

- `.env.example` defaults are drift-checked against
  `RulebookSettings` defaults (reasoning effort, token and upload
  limits). If a release changes any of those defaults in
  `src/rulebook/config.py`, update `.env.example` in the same pull
  request so the check passes.
- `CHANGELOG.md`: move the `Unreleased` entries under a new
  `[<npm-form version>] - <YYYY-MM-DD>` heading, with accurate
  release notes. Add a fresh empty `Unreleased` heading above it.

Then verify the derived values agree:

```bash
uv run python scripts/check_versions.py --sync
uv lock
uv run python scripts/check_versions.py
uv run rulebook --version
uv run python -c "import rulebook; print(rulebook.__version__)"
```

Expected: `check_versions.py` prints `Version check passed` and the
last two commands print the same PEP 440 version. If the version
check fails, fix `pyproject.toml` and re-run `--sync`; never edit
`web/package.json`, `word-addin/manifest.xml`, or
`examples/sample_playbook.yaml` by hand.

## 3. Release procedure

Branch protection on `main` requires a pull request with green CI
(WC-10), so a release is a pull request, not a direct push.

1. **Branch.** From an up-to-date `main`, create a release branch,
   for example `chore/wc-20-release-0-2-0-beta-1` (or the WC item
   number of the change driving the release).
2. **Changelog.** Move `Unreleased` entries into the new version
   section of `CHANGELOG.md` (section 2 above). Write what actually
   changed; do not carry over, inflate, or silently edit earlier
   numbers.
3. **Bump.** Edit `[project] version` in `pyproject.toml`, run the
   sync and verification commands in section 2, and confirm
   `git status` shows only the expected files: `pyproject.toml`,
   `uv.lock`, the three synced static files, `CHANGELOG.md`, and
   (item 5) `SECURITY.md` and `docs/WORLD_CLASS_PLAN.md`.
4. **Run the $0 gates** (section 4) and record the actual numbers
   for the pull request body. Docs-only lines of a release change
   still need the Python gate, because CI runs it on every pull
   request.
5. **Update `SECURITY.md`** if this release becomes the latest beta:
   change the supported-versions table to the new package version
   and tag, following the existing `0.2.0b0` / `v0.2.0-beta` entry.
6. **Update the plan.** In `docs/WORLD_CLASS_PLAN.md`, append a
   Session Log row with the version, the gate results, and the
   commit/PR references, and tick the Phase 4 checklist items in
   the pull request copy of that section.
7. **Privacy check.** Run the diff scan from `CONTRIBUTING.md`
   section 1: `git status --short` plus a scan of the diff for
   key-like strings and real data. Synthetic fixtures only; never
   commit `.env`, `runs/`, databases, or real contract data.
8. **Open and merge the pull request.** Title it with the version,
   for example `chore(release): 0.2.0b1`. Merge with squash only
   when the required checks are green (`Python 3.12`, `Python 3.13`,
   `Python 3.14`, `Lint and types`, `Web`, `Docker`, `Charts`), per WC-10.
9. **Wait for `main` CI.** Confirm the push build on `main` is green
   before tagging. Never tag a pre-squash branch commit: the tag
   must point at the merged `main` commit.
10. **Tag and push the tag (annotated and signed, WC-41):**

    ```bash
    git checkout main
    git pull
    git tag -s v0.2.0-beta.1 -m "Rulebook 0.2.0b1 (beta)"
    git push origin v0.2.0-beta.1
    git ls-remote --tags origin "v0.2.0-beta.1"
    ```

    Confirm the tag target equals the merged `main` commit
    (`git rev-parse "v0.2.0-beta.1^{commit}"` against `origin/main`),
    and verify the signature before pushing when possible:
    `git verify-tag v0.2.0-beta.1` (import the maintainer signing
    key first for GPG, or configure SSH signing with an
    `allowedSignersFile` pointing at the maintainer SSH public key;
    see section 7). The workflow also fails the run when the pushed
    tag is not annotated or carries no signature block, so an
    unsigned tag publishes nothing and the fix is a new signed tag
    on the next version (published tags are never moved).
11. **Publish the GitHub Release and PyPI package.** Pushing the
    tag in step 10 triggers `.github/workflows/release.yml`
    (WC-21), which builds the wheel and sdist with `uv build`,
    attaches `checksums-sha256.txt`, builds and pushes both Docker
    images to GHCR, creates the Release from the changelog section
    generated by `scripts/release_notes.py` (the template in
    section 5 is the source for its known-limitations wording, so
    fill the changelog placeholders in step 2 before tagging), and
    publishes the same distributions to PyPI as `rulebook-legal`
    (WC-29). Since WC-41 that run also attaches SLSA provenance
    (`dist/provenance.bundle.json`, generated by
    `actions/attest-build-provenance`) and CycloneDX SBOMs
    (`sbom/rulebook-legal-<PEP 440>.cyclonedx.json` from `uv export`
    over the shipped extras, plus `rulebook-backend-<tag>` and
    `rulebook-web-<tag>` SBOMs from Syft over both images) to the
    Release, pushes SLSA attestations for both GHCR images to the
    registry, signs both image digests keylessly with cosign, and
    enables PEP 740 attestations in the PyPI publish jobs. Beta and
    release-candidate tags are marked as
    pre-releases automatically. Before tagging, verify the workflow
    shape with a manual run: Actions, Release workflow, Run
    workflow. Manual runs default to a dry run (they validate the
    tag derived from `pyproject.toml`, build the distributions and
    checksums, generate the Python and image SBOMs and the
    distribution provenance, build both Docker images without
    pushing, and upload the artifacts to the run); GitHub and GHCR
    publishing, the signed-tag gate, the registry image provenance,
    and the cosign signing happen only on a tag push and first run
    for real on the next tagged release (WC-41, WC-21 pattern). Choosing the `testpypi` manual target
    instead uploads the built distributions to TestPyPI through
    the `testpypi` trusted publisher, which is the pre-release
    test upload for the pending version (see section 6). PyPI
    publishing is trusted publishing only: the publish jobs run in
    the `pypi` (real) and `testpypi` (test) GitHub environments and
    mint a short-lived OIDC token against the pending publishers
    registered for `release.yml`; no PyPI token or password is
    stored in the repo. PyPI versions can never be re-uploaded or
    reused, so if any part of a tagged release publishes wrongly,
    bump to the next version and tag again, exactly as for the
    git tag rule above.
12. **Verify the published release** (section 6), then record the
    tag and release URL in the Session Log (a small follow-up docs
    commit to `main` is the existing pattern for this).

If anything is wrong after tagging, do not move the tag. Bump to the
next version (for example `0.2.0b2`), repeat from step 2, and note
the bad tag in the Session Log.

## 4. Pre-release $0 gates

Run these locally and let CI repeat them. Record actual outputs
(pass counts, exit codes) in the pull request; "looks right" does
not count.

```bash
uv run pytest -q --cov=src/rulebook --cov-report=term --cov-report=json:.coverage.json --cov-fail-under=85
uv run python scripts/check_coverage.py
uv run ruff check src tests
uv run ruff format --check src tests
uv run mypy src/rulebook
uv run python scripts/check_versions.py
cd web && pnpm exec tsc --noEmit && pnpm build
docker build -t rulebook:ci .
docker build -t rulebook-web:ci -f web/Dockerfile web
```

Notes:

- The coverage floors are 85% total plus per-file floors for the CLI
  surface (85%), `review/benchmark.py` (80%), and `llm/client.py` (85%),
  enforced by `scripts/check_coverage.py` (WC-45); do not lower them
  for a release.
- Do not run `pnpm build` while `pnpm dev` is on port 3000, and
  delete `web/tsconfig.tsbuildinfo` if `tsc --noEmit` leaves it.
- Web fonts are tracked Latin-subset WOFF2 assets in `web/src/app/fonts/`
  loaded by `next/font/local` in `web/src/app/layout.tsx`; the SIL OFL 1.1
  license texts and provenance stay beside them. Do not reintroduce
  `next/font/google` or remote font URLs, so the release workflow's Docker
  web build stays offline-safe for fonts.
- If dependencies changed since the last release, also run the
  dependency audit gate from `CONTRIBUTING.md` (WC-18) and review
  open Dependabot and CodeQL alerts before tagging.
- No live LLM run is part of a release gate. Published benchmark
  numbers are only restated, never re-run, without a maintainer
  cost estimate and approval first (see `CONTRIBUTING.md`).
- Docker Compose smoke test, when Docker is available:
  `docker compose up --build`, then confirm `GET
  http://127.0.0.1:3000/onboarding` returns 200 against an empty
  database, then `docker compose down -v`.

## 5. Release notes template

The release workflow builds the Release body from the changelog
section (`scripts/release_notes.py`); this template is its source
for the known-limitations wording and the shape of manual backfill
notes. Replace every bracketed placeholder; delete sections that do
not apply. Keep the known-limitations list honest for this release.

```markdown
## Rulebook [<version>] - <YYYY-MM-DD>

[One or two sentences: what this release is for.]

### Highlights

- [Most important user-visible change.]

### Changed

- [Paste the Added / Changed / Fixed / Security bullets for this
  version from CHANGELOG.md, with PR links where available.]

### Upgrade notes

- [Migration steps, config default changes, or "No action needed."]

### Known limitations

- Pre-1.0: the API has no built-in per-user authentication and must
  stay on localhost (127.0.0.1) or a private network, or behind an
  authenticated reverse proxy. An optional shared API key
  (`RULEBOOK_API_KEY`, WC-33) can gate `/api/*`; it is off by default,
  is not per-user auth, and in the shipped Compose stack the web
  server injects the same server-side value upstream (WC-53).
- The Word add-in manifest checked into this repo points at
  https://localhost:3443 and is a development/sideload path;
  a production manifest is generated from the WC-31 template
  against a maintainer HTTPS domain (see `word-addin/README.md`).
- [Any release-specific limitation, or delete this bullet.]

### Verification

- $0 gates: [test count, coverage, lint/types/web/docker results]
- Full changelog: CHANGELOG.md [<version>] section.
```

## 6. After publishing: verify

- `gh release view <tag> --repo getrulebook/rulebook-legal` shows the
  notes, the correct target commit, and the pre-release flag state.
- The tag on the remote points at the merged `main` commit
  (`git ls-remote --tags origin <tag>`).
- The release workflow attachments are present and downloadable:
  the wheel and sdist built with `uv build` from the tagged tree,
  plus `checksums-sha256.txt` covering both. Verify the file names
  carry the package version from `pyproject.toml` and that the
  checksums verify (`sha256sum -c checksums-sha256.txt`).
- Provenance, signatures, and SBOMs (WC-41) verify from the
  published artifacts: `provenance.bundle.json` is present beside
  the distributions and
  `gh attestation verify <wheel-file> --repo getrulebook/rulebook-legal`
  succeeds for the wheel and sdist; the three
  `sbom/*.cyclonedx.json` files (Python dependencies, backend
  image, web image) are attached and parse as CycloneDX;
  `cosign verify ghcr.io/<owner>/rulebook@<digest> --certificate-identity-regexp 'https://github.com/getrulebook/rulebook-legal/.github/workflows/release.yml@.*' --certificate-oidc-issuer https://token.actions.githubusercontent.com`
  succeeds for both GHCR image digests (same form for
  `rulebook-web`), and the PyPI project page for the version shows
  PEP 740 attestations. The pushed tag object is annotated and
  signed: `git verify-tag <tag>` passes with the maintainer key
  imported, and GitHub shows the Verified marker for the tag.
- Docker images for this release are pushed by the release
  workflow to GHCR (`ghcr.io/<owner>/rulebook` and
  `ghcr.io/<owner>/rulebook-web`, overridable through the
  `RULEBOOK_GHCR_BACKEND_IMAGE` and `RULEBOOK_GHCR_WEB_IMAGE`
  repository variables). CI also builds both images on the pull
  request and on `main` (WC-13) but pushes nothing.
- The wheel and sdist are published to PyPI as `rulebook-legal`
  version `<PEP 440 version>` (WC-29): `https://pypi.org/project/rulebook-legal/`
  shows the same version, the short PyPI long description from
  `PYPI_README.md`, and the `[project.urls]` links. Verify a clean
  install in an isolated pipx home so no local checkout leaks in:
  `PIPX_HOME=$(mktemp -d) pipx run --spec rulebook-legal rulebook --help`
  must print the CLI help, and `--version` must print the release
  version. Before the first real upload of a version, upload that
  version to TestPyPI first (manual Release workflow run with the
  `testpypi` target, section 3 step 11) and repeat the pipx check
  against TestPyPI. The pipx run form verified in WC-29 (pipx
  1.20.0, with `PIPX_HOME` pointed at a fresh temporary directory
  and Python 3.12 for the created environment) is:
  `pipx run --backend pip --index-url https://test.pypi.org/simple/ --pip-args="--extra-index-url https://pypi.org/simple/" --spec rulebook-legal rulebook --help`
  (dependencies live on the real index, hence the extra index;
  the plain `PIP_INDEX_URL` environment form was not honored by
  the uv-backed pipx run in that verification). A version
  uploaded to TestPyPI cannot be re-uploaded there, so the test
  upload happens once per candidate version.
- `SECURITY.md` supported versions and the Session Log now name
  this release (steps 5 and 12).
- Monthly community cadence (WC-46): post a short update in the
  Discussions Announcements category
  (`https://github.com/getrulebook/rulebook-legal/discussions`)
  summarizing this release from its changelog section. If no release
  ships in a calendar month, post the monthly update anyway (work merged
  since the last post, groomed `good first issue` items, and how to
  help). The template and the grooming checklist live in
  `MAINTAINERS.md` under Community cadence.

## 7. Steps that cannot be automated (maintainer login required)

These need the repository owner's GitHub account or an external
account, so they stay manual even after WC-21:

- Uploading manual assets outside the automated set (for example
  the demo video on the grandfathered `v0.2.0-beta` Release page:
  `demo.mp4` and `demo.webm` hosted there under WC-22, replacing the
  `demo.gif` backfilled under WC-21; only the poster frame is kept
  in the repo) and confirming the page renders correctly. The
  release page itself is created by the workflow on a tag push.
  Re-recording or re-encoding that demo is tracked as WC-28.
- Confirming GHCR package visibility the first time images are
  pushed. The image names are decided in WC-21:
  `ghcr.io/<owner>/rulebook` and `ghcr.io/<owner>/rulebook-web`,
  overridable with the repository variables named in section 6.
- Repository Settings with no API equivalent, currently the social
  preview image upload (1200x630) if it ever needs replacing
  (WC-09).
- PyPI and TestPyPI account creation, login, 2FA, email
  verification, and recovering a locked account. The trusted
  publishing configuration itself is done (WC-29): pending
  publishers are registered on both indexes for `rulebook-legal`
  from `getrulebook/rulebook-legal` via `release.yml` in the
  `pypi` and `testpypi` GitHub environments, and the environments
  exist in repo settings. No PyPI credential is stored in the
  repo.
- Any `docs/` site publishing settings and custom domain (WC-32),
  and repo homepage updates that follow from it.
- Production Word add-in domain, Microsoft partner account, and
  AppSource submission (WC-31 checklist in `word-addin/README.md`:
  the manifest parameterization is done, the domain and Partner
  Center enrollment remain maintainer actions).
- Key rotation or credential changes if a release accidentally
  exposes a secret: rotate first, then follow `SECURITY.md`.
  Tagging over a committed secret never fixes it.
- Maintainer signing key setup for signed tags (WC-41): configure
  GPG signing or SSH signing (`gpg.format=ssh`,
  `user.signingkey` = the maintainer SSH public key) on the machine
  that cuts tags, and register the public key on the maintainer
  GitHub account so GitHub marks tags Verified. The workflow gate
  proves a signature block is present; only the maintainer key
  proves whose signature it is (section 6 verification). The
  signed annotated tag binds the merged `main` commit it points
  at; individual squash commits on `main` are not separately
  signature-enforced.

## 8. Security releases

Follow `SECURITY.md`: fix on `main` through the normal pull request
path, bump to the next beta or patch version, cut the release as
above, and publish the advisory with the fixed version named.
Do not describe an unpatched vulnerability in the changelog or the
release notes before the coordinated disclosure date.
