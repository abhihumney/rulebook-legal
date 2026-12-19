# Maintainers

This file names who reviews what in the Rulebook project, how community
work is kept groomed, and how the maintainer team grows. It is the public
record next to `CONTRIBUTING.md` (how to contribute) and `SECURITY.md`
(how to report a security problem privately).

## Who maintains the project today

As of 2026-12-12 the maintainer team has one person:

| Handle | Role | Review areas |
| :--- | :--- | :--- |
| [`abhihumney`](https://github.com/abhihumney) | Maintainer (sole) | All areas: Python core, API, web UI, Word add-in, CI and releases, documentation, and community triage |

No personal email address is published for this project. Contact routes:

| Topic | Route |
| :--- | :--- |
| Bugs and feature requests | GitHub issues (see `.github/ISSUE_TEMPLATE/`) |
| Questions, ideas, and show and tell | GitHub Discussions |
| Suspected security vulnerabilities | Private reporting only, per `SECURITY.md` (never a public issue) |
| Contribution questions | GitHub issues or Discussions, following `CONTRIBUTING.md` |

## Review responsibilities

The sole maintainer reviews across all areas today. The split below is
recorded now so areas can be handed to new maintainers without rewriting
the process when the team grows.

| Area | Paths reviewed | Notes |
| :--- | :--- | :--- |
| Core engine | `src/rulebook/ooxml/`, `src/rulebook/review/`, `src/rulebook/playbook/`, `src/rulebook/llm/`, `src/rulebook/corpus/`, `src/rulebook/drive/` | Parser and redliner changes carry the privacy and $0-gate rules in `CONTRIBUTING.md` section 1 and 3. |
| API and CLI | `src/rulebook/api/`, `src/rulebook/commands/`, `src/rulebook/cli.py`, `src/rulebook/config.py`, `src/rulebook/models.py` | Includes the optional shared API key (WC-33), rate limits (WC-35), and health endpoint (WC-34) behavior. |
| Web UI and Word add-in | `web/`, `word-addin/` | Word-facing changes keep the human `.docx` inspection gate in `AGENTS.md`. |
| CI, releases, and security | `.github/workflows/`, `Dockerfile`, `web/Dockerfile`, `scripts/`, `docs/RELEASING.md` | Branch protection requires the WC-13 CI checks on `main`. |
| Documentation and community | `README.md`, `docs/`, `CONTRIBUTING.md`, issue and discussion triage | Docs must stay truthful about limits; see `docs/WORLD_CLASS_PLAN.md` for tracked gaps. |

Response aims, with no service-level promise before 1.0:

- Private security reports follow the acknowledgement and triage aims in
  `SECURITY.md` (acknowledgement within 3 business days, triage within
  7 business days of acknowledgement).
- Pull requests and issues are reviewed best effort. Work that follows
  `docs/WORLD_CLASS_PLAN.md` (one WC item per session, $0 gates green,
  Session Log row in the same PR) is the fastest path through review.
- Live LLM runs, key rotations, and account actions are never merged
  without prior maintainer approval; see `CONTRIBUTING.md` section 3.

## Growing the team

When a second maintainer joins, in the same PR that adds them:

1. Add a row for their public GitHub handle and review areas to the table
   above (public handle only, and only with their consent).
2. Add or update `.github/CODEOWNERS` so their review areas are requested
   automatically.
3. Revisit the branch-protection posture recorded for the sole-maintainer
   era (0 required approvals, `enforce_admins: false`; see the WC-10 entry
   in the Decision Log of `docs/WORLD_CLASS_PLAN.md`).
4. Announce the change in a Discussions Announcements post.

Maintainer is a review responsibility, not a merge quota: the $0 gates
and the privacy boundary in `CONTRIBUTING.md` apply to maintainer PRs
exactly as they apply to contributor PRs.

## Community cadence

### Monthly project update

At least once a month, and after every release, the maintainers post a
short update in the
[Discussions Announcements category](https://github.com/getrulebook/rulebook-legal/discussions).
Release posts follow the verification steps in `docs/RELEASING.md`
section 6. Months without a release still get a post, so the cadence
does not depend on release timing. Suggested shape:

```markdown
## Shipped since the last update
- ...

## In progress
- ...

## Good first issues
- ...

## How to help
- Run the $0 gates from CONTRIBUTING.md and report the result.
- Pick up a `good first issue` (link) or open a synthetic-only repro.
```

### `good first issue` grooming

The newcomer queue is the live
[`good first issue` label](https://github.com/getrulebook/rulebook-legal/labels/good%20first%20issue).
Monthly grooming means:

- Every issue carrying the label is small, $0, and scoped in its body
  (goal, files to touch, and the verification command), with synthetic
  fixtures only.
- Items whose scope grows, or that turn out to need a live LLM run, a
  maintainer login, or a Word recording session, lose the label and link
  to the tracked item in `docs/WORLD_CLASS_PLAN.md` instead of carrying
  newcomer wording they no longer match.
- Closed or superseded issues are closed with a pointer to the work that
  replaced them, so the queue a newcomer sees is only work still open.

### Contributor recognition

Contributors are recognized in the Contributors section of `README.md`,
driven by [`.all-contributorsrc`](.all-contributorsrc) following the
[all-contributors specification](https://allcontributors.org/).
Installing the all-contributors bot is optional and is a maintainer
account action; until (or unless) it is installed, recognition lands by
pull request updating `.all-contributorsrc` and the README table
together, keeping the `ALL-CONTRIBUTORS-LIST` markers intact.
