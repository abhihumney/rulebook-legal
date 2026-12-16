import { defineConfig } from 'vite';

// Public origin baked into absolute social meta tags (canonical, og:url,
// og:image, twitter:image). Override at build time when deploying elsewhere:
//   SITE_URL=https://rulebook.example pnpm build
const SITE_URL = (
  process.env.SITE_URL || 'https://abhihumney.github.io/rulebook-legal/website'
).replace(/\/+$/, '');

const siteMeta = () => ({
  name: 'rulebook-site-meta',
  transformIndexHtml(html) {
    return html.replaceAll('%SITE_URL%', SITE_URL);
  },
});

// Relative base so the static build works at a domain root or any sub-path
// (for example GitHub Pages project sites).
export default defineConfig({
  base: './',
  plugins: [siteMeta()],
  build: {
    target: 'es2022',
    cssMinify: true,
    sourcemap: false,
    assetsInlineLimit: 2048,
    // Three.js is one intentional chunk (~620 kB raw, ~160 kB gzip).
    chunkSizeWarningLimit: 700,
  },
});
