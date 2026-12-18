# Design brief - Rulebook

## Summary
Rulebook is an open-source, privacy-first contract redlining engine with a Microsoft Word add-in and a Living Playbook that learns from a team's own negotiation history. It is for B2B legal teams who live in Word and want their judgment applied consistently, on infrastructure they control.

## Audience
- Primary: in-house counsel, legal ops leads, and boutique commercial firms negotiating B2B MSAs and SaaS agreements.
- Secondary: technical founders and open-source contributors who self-host Rulebook.
- Where the mark lives: Word add-in task pane, web dashboard, GitHub organisation avatar, docs site, favicon, conference slide, terminal banner.

## Brand adjectives
**Composed, precise, editorial, open, quietly bold.**
Avoid feeling: hyped, robotic, cold, corporate-blue, gimmicky.

## Promise
"The redline that learns." Your negotiation history, encoded into a Living Playbook that makes every redline more yours.

## Competitive landscape (December 2026)
- Harvey, Spellbook, Legora, Luminance, Robin AI, LegalOn, CoCounsel, Ironclad.
- Category conventions: navy and electric-blue gradients, violet glow orbs, sparkle icons, scales of justice, gavels, shields, generic document glyphs, chat bubbles. Legal AI currently looks like generic SaaS.
- Open territory: legal publishing and print craft (ink, paper, rules, margins) crossed with precision engineering. A warm editorial palette with one unmistakable accent stands apart from every blue-gradient competitor.

## Research notes
- Buyers distrust black-box legal AI: hallucinated citations, capped liability exceptions, over-editing, and documents leaving the building are the stated fears. Rulebook answers with deterministic invariant gates, native `.docx` track changes, local-first storage, BYO model (OpenRouter zero-data-retention, Ollama), and Apache-2.0.
- Public SEC EDGAR evidence: three Fortune 500 MSAs (Anthem/Castlight, Capital One/Inspirato, JPMorgan/CompoSecure) ran at about $0.10-$0.15 per agreement with zero track-changes corruptions. An expanded 20-agreement run (476,953 words, 1,519 edits) cost $3.55 total, $0.18 per agreement.
- Paid peers are quote-only per-seat platforms; Rulebook is $0 self-hosted with measured model cost. "Open source" and "your machine" are product features, not footnotes.

## Word map
- Rule: straightedge, rule line, baseline, margin, standard, principle.
- Book: spine, pages, spread, bookmark ribbon, index tab, folio, clause.
- Redline: strike, insertion caret, margin mark, track changes, red pen.
- Living / learns: loop, cycle, git branch, PR, compounding, memory.
- Open source: brackets, fork, public, Apache-2.0.
- Surgical: hairline precision, exactness, no collateral edits.

Intersections:
- A bookmark ribbon whose notch is a proofreader's insertion caret ("insert here").
- A letter R under revision: stem and bowl solid, leg inserted in redline red.
- A clause enclosed in brackets, the R breaking out as a redline rule.
- A rule line drawn through a page, ending in a caret.
- A paragraph mark whose bowl is a page spread.

## Mark type hypothesis
A compact symbol plus wordmark (combination mark): the symbol must hold at 16 px and emboss, while the wordmark carries the editorial voice. Explore a letterform (R), an abstract/pictorial mark (bookmark-caret), and a monogram (bracketed R) before choosing.

## Must work on
Favicon and Word add-in icon (16/32/64/80 px), app icon and GitHub avatar (square, rounded, circular crop), dark and light backgrounds, one colour, large format.

## Constraints
- No trademarked or existing marks copied.
- Avoid legal clichés: scales, gavels, shields, columns, courthouse.
- Palette should avoid category blue. Warm paper, deep ink, redline vermilion.
- Open-licence typefaces only (SIL OFL).

## Success criteria
- Reads as "precise but warm, editorial, trustworthy, open".
- Distinct on a shelf with Harvey, Spellbook, Legora.
- One-sentence idea; survives 16 px and one colour.
- Extends into motion and a Three.js web experience.

## Decision-maker
The maintainer (Abhishek Humney) delegated final art direction for this delivery; final direction chosen by the designer with concepts documented at `logo/concepts/`.

## Deliverables
- Final logo kit: symbol, horizontal lockup, stacked lockup, wordmark, colour / black / white / mono variants, favicon and web icon set, app icon, social preview.
- Presentation board and compact brand guidelines.
- Production marketing website with Three.js, built and verified.

## Assumptions
- Name stays "Rulebook" (one word, capital R), product name unchanged.
- Warm editorial palette (ink, paper, redline) chosen over the existing dashboard's blue accent; dashboard CSS is left untouched.
- Fonts: Fraunces (outlined wordmark, OFL) and Geist / Geist Mono (all live website text and code, OFL), self-hosted.
