# Rulebook charts

Deterministic D3 renderer for the expanded 20-agreement benchmark chart.

The chart is generated from the tracked, counts-only dataset
`charts/data/expanded-20msa-2026-12-12.json`:

1. `src/expanded-benchmarks.mjs` builds the SVG string with D3 scales and
   selections on a jsdom document.
2. `src/theme.mjs` holds the brand tokens, deterministic number/percent/currency
   formatters, and the base64 `@font-face` embedding for the vendored woff2 cuts.
3. `build.mjs` rasterizes the exact SVG string with `@resvg/resvg-js` using the
   vendored fonts (`loadSystemFonts: false`).

## Commands

Run from `charts/` with Node 22+ and pnpm 11.24.0:

```bash
pnpm install --frozen-lockfile
pnpm run build
```

`pnpm run build` writes `docs/assets/expanded-benchmarks.svg` and
`docs/assets/expanded-benchmarks.png` in the repo root. The plate uses a
1600x1200 logical canvas; the PNG is rasterized at 2400px wide (1.5x, 2400x1800).

The plate is a warm-paper editorial layout: masthead, Fraunces headline with
italic redline accent, five-stat rule, left edit-quality dot field (1,519 marks
in a 52x30 grid, deterministic `mulberry32(20261212)` shuffle, single Harmful
mark parked at a visible position), and a right 20-row agreement ledger sorted
by edits per 10,000 words with D3 stacked share bars, verdict markers and a
NSB/Boot Barn dagger footnote.

Smoke test to another directory without touching tracked assets:

```bash
pnpm run build -- --out-dir /tmp/rulebook-chart-smoke
pnpm run check -- --out-dir /tmp/rulebook-chart-smoke
```

`pnpm run check` renders the chart in memory and byte-compares both outputs
against the files in the output directory (default `docs/assets`). It exits
non-zero on any drift or missing file.

## Fonts

All fonts are SIL Open Font License 1.1 and live in `charts/fonts/` with their
license texts (`OFL-Geist.txt`, `OFL-Fraunces.txt`):

- `geist-latin.woff2`, `geist-mono-latin.woff2`, `fraunces-latin-normal.woff2`,
  `fraunces-latin-italic.woff2`: variable cuts embedded in the SVG.
- `raster/*.ttf`: static cuts used only by resvg for PNG rasterization, because
  resvg-js 2.6.2 does not parse woff2 or apply variable weight axes. Geist and
  Geist Mono instances were derived from the woff2 files at weights 400, 500 and
  600 (mono 400 and 500); Fraunces 600 normal and italic are the static brand
  cuts.

Nothing reads system fonts or fonts outside this directory.
