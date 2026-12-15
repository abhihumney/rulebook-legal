// Server-side proxy from the Next.js app to the FastAPI backend (WC-53).
//
// The browser (dashboard, Word taskpane, and plain download links) only
// ever talks to same-origin `/api/*` URLs, so it never carries the shared
// API key. This module runs only in the Next.js server (imported by the
// `/api/[...path]` route handler): it forwards the request to
// `RULEBOOK_API_URL`, strips any client-supplied auth headers, and, when
// `RULEBOOK_API_KEY` is configured on the web server, injects it as
// `X-API-Key`. Unset or blank means no header is injected, preserving the
// local no-key behaviour the API treats as a no-op (WC-33). The key value
// is never logged, echoed in a response, or exposed to the browser bundle
// (there is deliberately no `NEXT_PUBLIC_` form of it).

const DEFAULT_API_URL = "http://127.0.0.1:8000";

// Request headers that must not cross the proxy: hop-by-hop headers, the
// ones `fetch` recomputes for the upstream hop, browser cookies (the API
// uses no cookie auth), and any client-supplied credential headers (the
// server-side key, when configured, is the only one that may be sent).
const STRIPPED_REQUEST_HEADERS = new Set([
  "host",
  "connection",
  "content-length",
  "transfer-encoding",
  "cookie",
  "authorization",
  "x-api-key",
  // Client-supplied forwarding headers must never reach the API. The API
  // rate limiter keys on request.client.host; letting a browser tell the
  // upstream who it is would let it rotate buckets. Uvicorn proxy-header
  // trust is also disabled for the shipped CLI server (defence in depth).
  "forwarded",
  "x-forwarded-for",
  "x-forwarded-host",
  "x-forwarded-proto",
  "x-forwarded-port",
  "x-real-ip",
]);

// Response headers worth forwarding to the browser. Anything not listed
// (hop-by-hop headers, upstream content-length/encoding that `fetch` has
// already decoded) stays on the server side of the proxy.
const FORWARDED_RESPONSE_HEADERS = [
  "content-type",
  "content-disposition",
  "cache-control",
  "etag",
  "last-modified",
  "expires",
  "retry-after",
  "www-authenticate",
];

export interface ApiProxyEnv {
  apiUrl?: string;
  apiKey?: string;
  fetchFn?: typeof fetch;
}

export function buildUpstreamUrl(
  apiUrl: string | undefined,
  pathSegments: string[],
  search: string,
): string {
  const base = (apiUrl?.trim() || DEFAULT_API_URL).replace(/\/+$/, "");
  const path = pathSegments.map((segment) => encodeURIComponent(segment)).join("/");
  const query = search.startsWith("?") ? search : search ? `?${search}` : "";
  return `${base}/api/${path}${query}`;
}

export function buildProxyRequestHeaders(
  incoming: Headers,
  serverApiKey: string | undefined,
): Headers {
  const headers = new Headers();
  incoming.forEach((value, name) => {
    if (!STRIPPED_REQUEST_HEADERS.has(name.toLowerCase())) {
      headers.set(name, value);
    }
  });
  const key = serverApiKey?.trim() ?? "";
  if (key) {
    headers.set("x-api-key", key);
  }
  return headers;
}

export function buildProxyResponseHeaders(upstream: Headers): Headers {
  const headers = new Headers();
  for (const name of FORWARDED_RESPONSE_HEADERS) {
    const value = upstream.get(name);
    if (value !== null) {
      headers.set(name, value);
    }
  }
  return headers;
}

export async function proxyApiRequest(
  request: Request,
  pathSegments: string[],
  env: ApiProxyEnv = {},
): Promise<Response> {
  const fetchFn = env.fetchFn ?? fetch;
  const method = request.method.toUpperCase();
  const url = buildUpstreamUrl(env.apiUrl, pathSegments, new URL(request.url).search);
  const init: RequestInit & { duplex?: string } = {
    method,
    headers: buildProxyRequestHeaders(request.headers, env.apiKey),
    redirect: "manual",
  };
  if (method !== "GET" && method !== "HEAD" && request.body !== null) {
    // Stream the upload through instead of buffering it in the web server;
    // the API enforces its own size caps while reading (WC-16).
    init.body = request.body;
    init.duplex = "half";
  }

  let upstream: Response;
  try {
    upstream = await fetchFn(url, init);
  } catch {
    // Deliberately generic: the upstream address and failure detail stay
    // server-side, and no key material can leak into the response.
    return Response.json(
      { detail: "The Rulebook API could not be reached. Try again in a moment." },
      { status: 502 },
    );
  }

  return new Response(upstream.body, {
    status: upstream.status,
    statusText: upstream.statusText,
    headers: buildProxyResponseHeaders(upstream.headers),
  });
}
