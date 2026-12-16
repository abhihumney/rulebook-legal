# Rulebook website

Marketing site for Rulebook, built around "The Inserted R" identity in `../brand/`.
A standalone Vite + Three.js static site, separate from the MkDocs docs site and the
Next.js app in `../web/`.

## Stack

| Piece | Choice |
| --- | --- |
| Build | Vite 8 (`base: './'`, static output in `dist/`) |
| 3D hero | Three.js 0.187, an extruded R sculpture with a sliding redline leg |
| Smooth scroll | Lenis 1.3 |
| Type | Geist (display, UI, body) and Geist Mono (labels, code), self-hosted variable WOFF2 in `src/fonts/` |
| Markup / behavior | Hand-written semantic HTML, vanilla JS modules, no runtime framework |

Type note: the brand wordmark is the outlined Fraunces lockup in `../brand/`. On the
site, all live headings and body copy use Geist for legibility at every size; Fraunces
is not loaded. `--font-display` maps to `--font-sans`, so the few components styled
through the display token (ticker clauses, document mock, wireframe footer word) inherit
the same readable sans.

## Commands

Run from `website/` (Node 22+, pnpm):

| Task | Command |
| --- | --- |
| Dev server | `pnpm dev` (serves `http://127.0.0.1:5173/`) |
| Production build | `pnpm build` (writes `dist/`) |
| Preview build | `pnpm preview` (serves `dist/` at `http://127.0.0.1:4173/`) |

`node_modules/` and `dist/` are gitignored.

## Deployment

`pnpm build` produces a fully static `dist/` folder with relative asset URLs
(`./assets/...`, `./brand/...`), so it can be hosted at a domain root or any sub-path.

Absolute social meta tags (`<link rel="canonical">`, `og:url`, `og:image`,
`twitter:image`) are injected at build time by `vite.config.js`. The default origin is
the planned GitHub Pages sub-path:

```
https://abhihumney.github.io/rulebook-legal/website
```

Override it for any other origin, without editing source:

```bash
SITE_URL=https://rulebook.example pnpm build
```

The existing MkDocs Pages workflow (`.github/workflows/docs.yml`) only builds `site/`
from MkDocs and is untouched. Publishing this site requires adding a deploy job (for
example, uploading `website/dist` with `actions/upload-pages-artifact` or copying it into
a published sub-path) and setting `SITE_URL` to the real URL. Until then the social
image and canonical URLs point at the planned path.

## Structure

| Path | Purpose |
| --- | --- |
| `index.html` | All sections (preloader, nav, hero, ticker, Method, Inside Word, Proof, Privacy, Start, footer), inline SVG sprite and `%SITE_URL%` meta placeholders |
| `src/main.js` | Lenis scroll, loader, reveals, count-ups, nav theme/progress, Method scrollytelling, Word mock state cycler, 1,519-cell proof grid, provider selector, terminal tabs/copy, custom cursor, reduced-motion handling |
| `src/style.css` | Design tokens, every section, responsive breakpoints, `prefers-reduced-motion` fallbacks |
| `src/three/hero.js` | Three.js R sculpture: geometry, lighting, intro, pointer/scroll parallax, layout branches for phone/tablet/desktop |
| `src/fonts/` | Self-hosted Geist and Geist Mono variable fonts |
| `public/` | Favicons, app icons, `og.png`, `site.webmanifest`, `brand/` SVG marks and lockups |
| `vite.config.js` | Relative base, site metadata plugin (`SITE_URL`), chunk limit for the Three.js bundle |

## Content and privacy rules

- Copy uses aggregate benchmark numbers only and labels grades as simulated checks, not
  lawyer verdicts. It never names real counterparties, customers or deals.
- Mock data (`Contract.docx`, `MSA_Counterparty_v4.docx`, `deal-folders/`) is
  synthetic placeholder text.
- Three.js is one intentional ~620 kB chunk (~160 kB gzip); `chunkSizeWarningLimit` in
  `vite.config.js` reflects that.
- Fonts and every script and stylesheet are self-hosted and bundled. The page makes no
  third-party network requests at runtime.

## QA checklist

- `pnpm build` and `pnpm preview`: verify fonts, icons, manifest, `og.png`, brand SVGs
  and the R sculpture at desktop and phone widths.
- Keyboard: method steps, Word tabs (arrow keys), provider chips (arrow keys), terminal
  tabs and the copy button.
- `prefers-reduced-motion: reduce`: no intro animation, static hero render, no ticker or
  dot-grid motion, all content visible.
