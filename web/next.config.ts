import type { NextConfig } from "next";

import { securityHeaderRules } from "./src/lib/securityHeaders";

// `/api/*` is proxied by the server route handler in
// `src/app/api/[...path]/route.ts` (WC-53), not by rewrites: only a route
// handler can inject the server-side `RULEBOOK_API_KEY` header (WC-33)
// while keeping the key out of the browser. `RULEBOOK_API_URL` is read by
// that handler at request time (default `http://127.0.0.1:8000` locally,
// `http://api:8000` in Docker Compose).
const nextConfig: NextConfig = {
  distDir: process.env.NEXT_DIST_DIR || ".next",
  async headers() {
    return securityHeaderRules();
  },
};

export default nextConfig;
