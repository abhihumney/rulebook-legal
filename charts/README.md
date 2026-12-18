# Rulebook charts

Deterministic D3 renderer for the three README plates. Each plate is built
from a tracked, counts-only dataset in `charts/data/`:

| Plate | Dataset | Renderer | Output |
| :--- | :--- | :--- | :--- |
| Expanded 20-agreement benchmark | `expanded-20msa-2026-12-12.json` | `src/expanded-benchmarks.mjs` | `docs/assets/expanded-benchmarks.svg/.png` (1600x1200, PNG 2400x1800) |
| Fortune 500 SEC benchmark | `sec-benchmarks.json` | `src/sec-benchmarks.mjs` | `docs/assets/sec-benchmarks.svg/.png` (1600x1136, PNG 2400x1704) |
| How it compares | `how-it-compares.json` | `src/how-it-compares.mjs` | `docs/assets/how-it-compares.svg/.png` (1600x1200, PNG 2400x1800) |

1. Each renderer builds the SVG string with D3 scales and selections on a
   jsdom document.
2. `src/theme.mjs` holds the brand tokens, deterministic number/percent/currency
   formatters, and the base64 `@font-face` embedding for the vendored woff2 cuts.
3. `src/editorial.mjs` holds the shared masthead, stat-band, text, line and
   wrapping helpers used by the two newer plates; the expanded plate keeps its
   original renderer untouched so its byte-pinned output stays stable.
4. `build.mjs` rasterizes each SVG string with `@resvg/resvg-js` using the
   vendored fonts (`loadSystemFonts: false`).

## Commands

Run from `charts/` with Node 22+ and pnpm 11.24.0:

```bash
pnpm install --frozen-lockfile
pnpm run build
```

`pnpm run build` writes all three SVG and PNG pairs to `docs/assets/`.
The plates use a warm-paper editorial layout: masthead, Geist 600 headline with
a redline color accent (no italic, matching the website and
`brand/GUIDELINES.md`), hairline rules, one redline accent, and deterministic
output. The SEC benchmark and How it compares plates embed only the Geist and
Geist Mono cuts they use; the expanded benchmark plate keeps the original
Fraunces headline and full font set so its byte-pinned output stays stable.

Smoke test to another directory without touching tracked assets:

```bash
pnpm run build -- --out-dir /tmp/rulebook-chart-smoke
pnpm run check -- --out-dir /tmp/rulebook-chart-smoke
```

`pnpm run check` renders all three plates in memory and byte-compares the six
SVG and PNG outputs against the files in the output directory (default
`docs/assets`). It exits non-zero on any drift or missing file.

## Fonts

All fonts are SIL Open Font License 1.1 and live in `charts/fonts/` with their
license texts (`OFL-Geist.txt`, `OFL-Fraunces.txt`):

- `geist-latin.woff2`, `geist-mono-latin.woff2`, `fraunces-latin-normal.woff2`,
  `fraunces-latin-italic.woff2`: variable cuts embedded in the SVG. The two
  editorial plates pass `fonts: [Geist, Geist Mono]` to `startPlate` so their
  SVGs embed only the faces they render; the expanded plate embeds all four.
- `raster/*.ttf`: static cuts used only by resvg for PNG rasterization, because
  resvg-js 2.6.2 does not parse woff2 or apply variable weight axes. Geist and
  Geist Mono instances were derived from the woff2 files at weights 400, 500 and
  600 (mono 400 and 500); Fraunces 600 normal and italic are the static brand
  cuts.

Nothing reads system fonts or fonts outside this directory.
