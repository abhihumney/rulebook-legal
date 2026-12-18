export interface SecurityHeader {
  key: string;
  value: string;
}

/**
 * Single source of truth for the basic security headers sent by the Next.js
 * app on every route.
 *
 * `X-Frame-Options` and `Content-Security-Policy` `frame-ancestors` are
 * deliberately omitted: the Word taskpane is iframed by Office hosts and the
 * correct allowlist needs a real Word-host verification. HSTS belongs at the
 * TLS terminator, not in the app.
 */
export const SECURITY_HEADERS: readonly SecurityHeader[] = [
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
  { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
];

export function securityHeaderRules(): { source: string; headers: SecurityHeader[] }[] {
  return [
    {
      source: "/:path*",
      headers: SECURITY_HEADERS.map((header) => ({ ...header })),
    },
  ];
}
