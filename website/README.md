# Rulebook website

Marketing site for Rulebook, built around "The Inserted R" identity in `../brand/`.
A standalone Vite + Three.js static site, separate from the MkDocs docs site and the
Next.js app in `../web/`.

## Stack

| Piece | Choice |
| --- | --- |
| Build | Vite 8 (`base: './'`, static output in `dist/`) |
| 3D hero | Three.js 0.187, a subtle full-screen GLSL ink backdrop: slow charcoal smoke with a low ember glow behind the demo player |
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
(`./assets/...`, `./brand/...`, `./media/...`).

Production lives at **https://getrulebook.com** on Cloudflare, served by the
`getrulebook-site` Worker defined in `../site-edge/` (`wrangler.jsonc` +
`src/worker.ts`). The Worker adds security headers (HSTS, `X-Frame-Options`, CSP
Report-Only), 301s `www.getrulebook.com` to the apex on every route, keeps the
`/api/waitlist` D1 endpoint with rate limiting and a honeypot, serves the branded
404 page, and streams `/media/*` with byte-range support and a 1-day
`must-revalidate` cache. Static assets come from `site-edge/dist/`, synced from
`website/dist/`.

To publish this site, use the protected `Site deploy` workflow
(`.github/workflows/site-deploy.yml`) or the local commands from
[`../site-edge/README.md`](../site-edge/README.md):

1. `pnpm --dir website install --frozen-lockfile && pnpm --dir website build`
2. `node site-edge/scripts/sync-dist.mjs`
3. `pnpm --dir site-edge install --frozen-lockfile`
4. `pnpm --dir site-edge test && pnpm --dir site-edge exec tsc --noEmit`
5. `pnpm --dir site-edge exec wrangler deploy --dry-run`

Production deploys require the protected GitHub `production` environment and a
maintainer approval; see `../site-edge/README.md` for the one-time environment
and Cloudflare API token setup. The archived `~/Antigravity/getrulebook-web`
folder is not a deploy path and its scripts refuse to run.

Absolute social meta tags (`<link rel="canonical">`, `og:url`, `og:image`,
`twitter:image`) are injected at build time by `vite.config.js`. The default origin is
`https://getrulebook.com`. Override it for any other origin, without editing source:

```bash
SITE_URL=https://rulebook.example pnpm build
```

The existing MkDocs Pages workflow (`.github/workflows/docs.yml`) only builds `site/`
from MkDocs and is untouched; docs remain at https://getrulebook.github.io/rulebook-legal/.

## Search appearance (Google)

`index.html` carries `Organization` and `WebSite` JSON-LD (name Rulebook, logo
`icon-512.png`), a 48x48 PNG favicon link first, `og:site_name`, canonical and Open Graph
tags. `public/robots.txt` and `public/sitemap.xml` point at `https://getrulebook.com/`.

Google search results only change after Googlebot recrawls the home page. After a
deploy, use Search Console (the domain property is verified by DNS TXT records) and run
URL Inspection on `https://getrulebook.com/` to request indexing. Favicon and site name
refreshes can trail the recrawl by days to a few weeks.

## Structure

| Path | Purpose |
| --- | --- |
| `index.html` | All sections (preloader, nav, hero with inline demo player, ticker, Method, Inside Word, Proof, Privacy, Start, footer), inline SVG sprite and `%SITE_URL%` meta placeholders |
| `src/main.js` | Lenis scroll, loader, reveals, count-ups, nav theme/progress, hero video overlay/chapters/timecode and demo triggers, hero player tilt, Method scrollytelling, Word mock state cycler, 1,519-cell proof grid, provider selector, terminal tabs/copy, custom cursor, reduced-motion handling |
| `src/style.css` | Design tokens, every section, responsive breakpoints, `prefers-reduced-motion` fallbacks |
| `src/three/hero.js` | Three.js hero backdrop: a single full-screen shader of domain-warped simplex ink with ember light focused behind the demo player. Capped pixel ratio (1.5 desktop, 1 compact), intro fade, pointer parallax, scroll drift, offscreen pause and static render under reduced motion; falls back to the CSS hero gradient when WebGL is unavailable |
| `src/fonts/` | Self-hosted Geist and Geist Mono variable fonts |
| `public/` | Favicons, app icons, `og.png`, `site.webmanifest`, `brand/` SVG marks and lockups, Cloudflare `_headers` |
| `public/media/` | Self-hosted demo video (`demo.mp4`, 1080p H.264 + AAC) and its poster frame (`demo-poster.jpg`, 1280x720) |
| `vite.config.js` | Relative base, site metadata plugin (`SITE_URL`), chunk limit for the Three.js bundle |

## Demo video

The demo player is the hero's right-hand product screen (`figure#demo.screening`): copy
and calls to action on the left, the poster and player on the right, stacked on tablets
and phones with the player directly under the copy. The 3D hero backdrop sits behind it,
so the product screen itself is the hero visual. The player never sends visitors to
GitHub.

- Source: the `v0.3.0-beta.1` release asset `demo.mp4` (the full 1080p download of the
  1m45s walkthrough linked from the root README) and the frame from
  `origin/main:docs/demo-poster.jpg`, copied into `public/media/` so the files are
  same-origin and ship with the static build.
- Clip: 105.3 seconds, 1.2x speed, 1920x1080, 30 fps, H.264 with AAC stereo audio and
  burned-in captions. 21.4 MB. Chapters mirror the recording: `00:00` cold-start
  onboarding, `00:22` deal review and safety gates, `00:35` native Word add-in, `01:22`
  Living Playbook.
- Behavior: the poster button hides itself on play and hands over to native controls
  with sound on. A top bar shows state (`Ready`, `Playing`, `Paused`, `Ended`) and
  elapsed/total time. Chapter buttons seek and play, highlight the current section, and
  the overlay returns with `Replay` when the clip ends.
- Triggers: the hero secondary button "Watch the demo" and the Start section's "Watch
  the demo" both carry `data-play-demo`. A click starts playback in the click gesture
  (so sound is allowed on every browser) and scrolls the player into view if it is not
  already fully visible; on desktop the hero player plays in place with no scroll.
- Tilt: on fine pointers the player card tilts a few degrees toward the pointer, then
  eases flat while the video plays so the frame stays crisp. Disabled under reduced
  motion and touch.
- No JS: the `<video controls>` element plays natively; the overlay and chapter bar are
  hidden by the `<noscript>` style, and the anchors fall back to a plain jump to `#demo`.
- When a new cut ships, replace `public/media/demo.mp4` and `demo-poster.jpg`, update
  the `data-seek` values in `index.html`, and update the `1:45` label strings and
  `FALLBACK_DURATION` in `src/main.js`.

## Content and privacy rules

- Copy uses aggregate benchmark numbers only and labels grades as simulated checks, not
  lawyer verdicts. It never names real counterparties, customers or deals.
- The demo video uses synthetic fixtures only: Meridian Cloud, Inc., Northstar Logistics
  Corp., the Northstar Enterprise SaaS MSA, and synthetic reviewer names.
- Mock data (`Contract.docx`, `MSA_Counterparty_v4.docx`, `deal-folders/`) is
  synthetic placeholder text.
- Three.js is one intentional ~620 kB chunk (~160 kB gzip); `chunkSizeWarningLimit` in
  `vite.config.js` reflects that.
- Fonts and every script and stylesheet are self-hosted and bundled. The page itself
  makes no third-party network requests at runtime; Cloudflare may inject its
  cookieless Web Analytics beacon at the edge.

## QA checklist

- `pnpm build` and `pnpm preview`: verify fonts, icons, manifest, `og.png`, brand SVGs,
  the R sculpture and the inline demo video (`media/demo.mp4`, 1080p with audio) at
  desktop and phone widths.
- Demo: poster button and both "Watch the demo" buttons start playback with sound; the
  hero player covers the poster with native controls in place, and the Start trigger
  scrolls the player to 92 px below the viewport top; chapter buttons seek and move the
  active marker; the status and timecode follow play, pause and end; `Replay` restarts.
- Hero: the ink shader stays dark behind the copy column, its ember glow gathers behind
  the player, pointer tilt on the player card flattens during playback, and the layout
  holds at 1440, 1024, 820 and 390 px widths. With `no-webgl` the CSS gradient stands in.
- Keyboard: method steps, Word tabs (arrow keys), provider chips (arrow keys), terminal
  tabs, the copy button, the poster button and the chapter buttons.
- `prefers-reduced-motion: reduce`: no intro animation, static hero render, no ticker or
  dot-grid motion, all content visible.
