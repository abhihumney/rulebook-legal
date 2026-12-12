# Changelog

All notable changes to Rulebook are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).
Version numbers follow the single source of truth in `pyproject.toml`
(`[project] version`, PEP 440), with derived forms explained in
`docs/RELEASING.md`. Pre-1.0, minor and patch numbers may both carry
breaking changes, so read the entries below rather than assuming
semantic-versioning stability.

Update the `Unreleased` section in the same pull request as any
user-visible change. On release, move those entries under the new
version heading with the release date. See `docs/RELEASING.md`.

## [0.2.0-beta.1]

### Added

- rulebook-legal: Localization readiness assessment (WC-48): the new `docs/localization.md`
  page records that the web UI is en-US only, inventories the hardcoded
  user-visible strings per surface (dashboard 55, onboarding 89, playbook
  51, PRs 58, Word taskpane 81, shared shell 9, library labels 54, 397
  total), notes that no locale handling exists beyond `<html lang="en">`
  and browser date formatting, and names `next-intl` as the lightweight
  approach a future localization effort would pick without adding
  translation files, locale routes, or a dependency now. Guarded by
  `tests/test_localization.py`.

- Sustainability statement (WC-47): `.github/FUNDING.yml` lists the
## [Unreleased]

### Added