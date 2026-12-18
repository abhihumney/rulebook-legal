# Rulebook brand guidelines (compact edition)

## 1. The idea

**The Inserted R.** A geometric R caught mid-revision: the stem and bowl stand firm while the leg is an inserted redline stroke, slid out past the baseline. One letter, one edit, one sentence to remember.

It says contract redlining without a gavel, a scale or a sparkle. It can be animated: the leg slides in, settles, and locks. That is the entire motion system.

## 2. Construction

- Canvas: 256 x 256 units.
- Cap height 192 units (y 28 to 220), stem 48 units wide.
- Bowl radius 62 units (outer), counter radius 23 units.
- Leg: a 45 degree stroke, 48 units wide horizontally, 14 unit gap under the bowl, ending 6 units past the baseline.
- Two inks only: warm ink for stem and counter, redline vermilion for the inserted leg.
- Small-size cut: wider gap, shorter leg, centred inside tiles and favicons.

| Clear space | Minimum sizes |
| --- | --- |
| At least half the cap height on all sides, or the width of the stem, whichever is larger. | Symbol: 16 px. Horizontal lockup: 96 px wide. Stacked lockup: 64 px wide. |

## 3. Colour

| Token | Hex | Use |
| --- | --- | --- |
| Ink | `#111110` | Primary type, stem, dark surfaces. Warm black, never pure #000 |
| Paper | `#F5F0E6` | Primary light surface, reversed type |
| Paper deep | `#EBE4D6` | Hairlines, cards, secondary surfaces on paper |
| Redline | `#E8432B` | The inserted leg, strike accents, focus states, display emphasis |
| Graphite | `#57534B` | Secondary text on paper (AA at 16 px) |
| Ink soft | `#A8A296` | Secondary text on ink, captions |
| Rule | `#1111101F` | Borders and dividers on paper |

Contrast: ink on paper 16.6:1. Paper on ink 16.6:1. Redline on paper 3.5:1, so use it for display type, large graphics and UI accents, not small body copy. Redline on ink 4.7:1. Graphite on paper 6.9:1.

Rules:
- Keep the leg redline on light and dark surfaces. Never recolour it to match the stem.
- One-colour reproduction uses `*-black.svg`, `*-white.svg` or `*-mono-*.svg`. That is the only time the leg becomes single-ink.
- Never place the two-colour mark on red, blue or patterned backgrounds. Use ink, paper or a photograph dark enough for paper and redline to hold.

## 4. Typography

| Role | Typeface | Licence | Notes |
| --- | --- | --- | --- |
| Wordmark | Fraunces (variable) | SIL OFL | Outlined paths only. Optical size 144, weight 600, SOFT 0, WONK 0, tracking 0 |
| Website display, interface and body | Geist (variable) | SIL OFL | Weights 400 to 640, tight tracking at display sizes, normal at text sizes. The website uses Geist for every live heading and paragraph so copy stays legible at all sizes |
| Code and clause references | Geist Mono | SIL OFL | Uppercase labels, clause numbers, terminal, timestamps |

The live Fraunces cut is available for print, decks and editorial when a serif voice is wanted, but the marketing website does not load it. Headlines there are Geist 600 with tight tracking; the redline strike on the hero word carries the editorial accent instead of an italic.

Wordmark settings: Fraunces, optical size 144, weight 600, SOFT 0, WONK 0, tracking 0. Outlined to paths in all logo files. Never set the logo as live text.

Body copy sits between 60 and 72 characters per line. Sentence case for headings. Uppercase Geist Mono labels carry a letter spacing of 0.08 to 0.12 em.

## 5. Lockups and files

| File | Use |
| --- | --- |
| `logo/rulebook-horizontal.svg` | Default lockup: website header, docs, README on light, decks |
| `logo/rulebook-horizontal-reversed.svg` | Default lockup on ink or dark photography |
| `logo/rulebook-stacked.svg` / `-reversed.svg` | Square and vertical spaces, covers, merchandise |
| `logo/rulebook-symbol.svg` / `-reversed.svg` | Tight spaces, embossing, motion, when the name is already present |
| `logo/rulebook-wordmark.svg` / `-reversed.svg` | Footer credits, text-led layouts |
| `logo/rulebook-app-icon.svg` | Ink rounded tile with paper R and redline leg (Word add-in, app icon) |
| `logo/rulebook-app-icon-redline.svg` | Redline tile with paper R, campaign and launch use |
| `logo/rulebook-symbol-small.svg` | Simplified small-size cut for favicons and tiles |
| `logo/*-black.svg`, `*-white.svg`, `*-mono-*.svg` | One-colour reproduction |
| `web/` | favicon.ico, favicon.svg, PNG favicons, apple-touch-icon, icon-192, icon-512, maskable-512, site.webmanifest, head-snippet.html |
| `png/` | High-resolution PNG previews of each master |
| `board/` | Final presentation board (HTML and 1280x800 slide PNGs) |
| `social/rulebook-social-preview-1200x630.png` | Open Graph and social sharing |

## 6. Misuse

Do not stretch, rotate, outline, add shadows or glow, put the lockup inside another shape, tighten the gap between the leg and the bowl, move the leg below the baseline, or set the wordmark in another typeface. Do not add a tagline lockup without approval; the mark and the name are enough.

## 7. Motion

The leg is the animation. It enters from lower right along its 45 degree axis, overshoots by 6 units and settles. Easing is a long, smooth deceleration (ease-out quint or expo, 700 to 1100 ms). No bounce, no spin, no sparkle. On the website, the same displacement drives scroll effects: paper strips slide, clauses are struck, and the leg separates as the page opens.

## 8. Voice

Few words, calm and precise. Short declarative headlines in Geist 600. Plain operational detail in Geist 400. No hype, no "revolutionary", no "supercharge". Show the mechanism instead of claiming magic. Always state that Rulebook is not legal advice and that simulated benchmark grades are not lawyer verdicts.

## 9. Open licence and legal line

Rulebook is open source under Apache-2.0. Fraunces, Geist and Geist Mono are used under the SIL Open Font License. Rulebook is a software product, not a law firm, and its output is not legal advice.
