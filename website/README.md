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
| `index.html` | All sections (preloader, nav, hero, ticker, Demo, Method, Inside Word, Proof, Privacy, Start, footer), inline SVG sprite and `%SITE_URL%` meta placeholders |
| `src/main.js` | Lenis scroll, loader, reveals, count-ups, nav theme/progress, Demo video overlay/chapters/timecode, Method scrollytelling, Word mock state cycler, 1,519-cell proof grid, provider selector, terminal tabs/copy, custom cursor, reduced-motion handling |
| `src/style.css` | Design tokens, every section, responsive breakpoints, `prefers-reduced-motion` fallbacks |
| `src/three/hero.js` | Three.js R sculpture: geometry, lighting, intro, pointer/scroll parallax, layout branches for phone/tablet/desktop |
| `src/fonts/` | Self-hosted Geist and Geist Mono variable fonts |
| `public/` | Favicons, app icons, `og.png`, `site.webmanifest`, `brand/` SVG marks and lockups |
| `public/media/` | Self-hosted demo video (`demo.webm` VP9, `demo.mp4` H.264) and its poster frame (`demo-poster.jpg`) |
| `vite.config.js` | Relative base, site metadata plugin (`SITE_URL`), chunk limit for the Three.js bundle |

## Demo video

The `#demo` section (first section after the hero ticker, `00 · Watch it run`) plays the
demo inline with the browser's native video controls; it never sends visitors to GitHub.
The Start section's "Watch the demo" button is an in-page anchor to `#demo`.

- Source: the public `v0.2.0-beta` release assets `demo.mp4` and `demo.webm`, plus the
  poster frame from `docs/demo-poster.jpg`, copied into `public/media/` so the files are
  same-origin and ship with the static build.
- Clip: 85.6 seconds, 720x406, 15 fps, no audio track. Chapters mirror the recording:
  `00:00` tracked edits in Word, `00:55` suggested playbook updates, `01:06` Living
  Playbook, `01:11` playbook setup.
- Behavior: the poster button hides itself on play and hands over to native controls.
  A top bar shows state (`Ready`, `Playing`, `Paused`, `Ended`) and elapsed/total time.
  Chapter buttons seek and play, highlight the current section, and the overlay returns
  with `Replay` when the clip ends.
- No JS: the `<video controls>` element plays natively; the overlay and chapter bar are
  hidden by the `<noscript>` style.
- When a new cut ships, replace the three files in `public/media/`, update the
  `data-seek` values in `index.html`, and update the `1:26` label strings and
  `FALLBACK_DURATION` in `src/main.js`.

## Content and privacy rules

- Copy uses aggregate benchmark numbers only and labels grades as simulated checks, not
  lawyer verdicts. It never names real counterparties, customers or deals.
- The demo video is the existing public release recording from `v0.2.0-beta`, linked
  from the root README. Its Word segment shows a public-filing benchmark document and
  the maintainer's own comment name; the dashboard segments use a synthetic company.
  Re-cut with synthetic fixtures before promoting the video beyond the existing release.
- Mock data (`Contract.docx`, `MSA_Counterparty_v4.docx`, `deal-folders/`) is
  synthetic placeholder text.
- Three.js is one intentional ~620 kB chunk (~160 kB gzip); `chunkSizeWarningLimit` in
  `vite.config.js` reflects that.
- Fonts and every script and stylesheet are self-hosted and bundled. The page makes no
  third-party network requests at runtime.

## QA checklist

- `pnpm build` and `pnpm preview`: verify fonts, icons, manifest, `og.png`, brand SVGs,
  the R sculpture and the inline demo video (`media/demo.webm` and fallback `demo.mp4`)
  at desktop and phone widths.
- Demo: poster button starts playback and hides itself; chapter buttons seek and move the
  active marker; the status and timecode follow play, pause and end; `Replay` restarts.
- Keyboard: method steps, Word tabs (arrow keys), provider chips (arrow keys), terminal
  tabs, the copy button, the poster button and the chapter buttons.
- `prefers-reduced-motion: reduce`: no intro animation, static hero render, no ticker or
  dot-grid motion, all content visible.
