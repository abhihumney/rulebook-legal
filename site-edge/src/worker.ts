import { MEDIA_SIZES } from "./media-sizes";

interface ByteRange {
  start: number;
  end: number;
}

// CSP is shipped as Report-Only during the first QA cycle. Rename the header to
// Content-Security-Policy (in this file and website/public/_headers) once the
// browser console shows no unintended violations.
const SECURITY_HEADERS: Record<string, string> = {
  "X-Content-Type-Options": "nosniff",
  "Referrer-Policy": "strict-origin-when-cross-origin",
  "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
  "Strict-Transport-Security": "max-age=31536000; includeSubDomains",
  "X-Frame-Options": "DENY",
  "Content-Security-Policy-Report-Only": "default-src 'self'; script-src 'self' https://static.cloudflareinsights.com; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; media-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'; object-src 'none'; upgrade-insecure-requests",
};

const MEDIA_CACHE_CONTROL = "public, max-age=86400, must-revalidate";
const MAX_WAITLIST_BODY_BYTES = 4096;

const MEDIA_MIME_BY_EXT: Record<string, string> = {
  ".mp4": "video/mp4",
  ".webm": "video/webm",
  ".vtt": "text/vtt; charset=utf-8",
  ".webp": "image/webp",
  ".jpg": "image/jpeg",
  ".jpeg": "image/jpeg",
};

function mediaContentType(pathname: string, fallback: string | null): string {
  const lower = pathname.toLowerCase();
  for (const [ext, mime] of Object.entries(MEDIA_MIME_BY_EXT)) {
    if (lower.endsWith(ext)) return mime;
  }
  return fallback || "application/octet-stream";
}

function parseRangeHeader(header: string, totalBytes: number): ByteRange | "unsatisfiable" | null {
  if (!header.startsWith("bytes=")) return null;
  const spec = header.slice(6).split(",")[0]?.trim();
  if (!spec) return null;

  const dashIdx = spec.indexOf("-");
  if (dashIdx === -1) return "unsatisfiable";

  const startStr = spec.slice(0, dashIdx).trim();
  const endStr = spec.slice(dashIdx + 1).trim();

  if (startStr === "") {
    const suffixLen = Number(endStr);
    if (!Number.isInteger(suffixLen) || suffixLen <= 0) return "unsatisfiable";
    const start = Math.max(0, totalBytes - suffixLen);
    return { start, end: totalBytes - 1 };
  }

  const start = Number(startStr);
  if (!Number.isInteger(start) || start < 0 || start >= totalBytes) {
    return "unsatisfiable";
  }

  if (endStr === "") {
    return { start, end: totalBytes - 1 };
  }

  const rawEnd = Number(endStr);
  if (!Number.isInteger(rawEnd) || rawEnd < start) {
    return "unsatisfiable";
  }

  return { start, end: Math.min(rawEnd, totalBytes - 1) };
}

function sliceByteStream(
  source: ReadableStream<Uint8Array>,
  start: number,
  end: number,
): ReadableStream<Uint8Array> {
  let offset = 0;
  const reader = source.getReader();

  return new ReadableStream<Uint8Array>({
    async pull(controller) {
      while (true) {
        const { done, value } = await reader.read();
        if (done) {
          controller.close();
          return;
        }
        const chunkStart = offset;
        const chunkEnd = offset + value.byteLength - 1;
        offset += value.byteLength;

        if (chunkEnd < start) {
          continue;
        }
        if (chunkStart > end) {
          await reader.cancel();
          controller.close();
          return;
        }

        const sliceStart = Math.max(0, start - chunkStart);
        const sliceEnd = Math.min(value.byteLength, end - chunkStart + 1);
        controller.enqueue(value.subarray(sliceStart, sliceEnd));

        if (chunkEnd >= end) {
          await reader.cancel();
          controller.close();
          return;
        }
        return;
      }
    },
    async cancel(reason) {
      await reader.cancel(reason);
    },
  });
}

async function handleMedia(request: Request, env: Env, pathname: string): Promise<Response> {
  if (request.method !== "GET" && request.method !== "HEAD") {
    return new Response("Method Not Allowed", {
      status: 405,
      headers: { Allow: "GET, HEAD", ...SECURITY_HEADERS },
    });
  }

  const assetReq = new Request(request.url, {
    method: "GET",
    headers: { "Accept-Encoding": "identity" },
  });
  const assetResp = await env.ASSETS.fetch(assetReq);
  if (!assetResp.ok) {
    return withSecurityHeaders(assetResp);
  }

  const contentLength =
    MEDIA_SIZES[pathname] ?? Number(assetResp.headers.get("content-length") || "0");
  const contentType = mediaContentType(pathname, assetResp.headers.get("content-type"));
  const baseHeaders = new Headers({
    "Content-Type": contentType,
    "Accept-Ranges": "bytes",
    "Cache-Control": pathname.endsWith(".vtt")
      ? "public, max-age=3600"
      : MEDIA_CACHE_CONTROL,
    ...SECURITY_HEADERS,
  });

  const etag = assetResp.headers.get("etag");
  if (etag) baseHeaders.set("ETag", etag);

  const rangeHeader = request.headers.get("range");
  if (rangeHeader && contentLength > 0) {
    const parsed = parseRangeHeader(rangeHeader, contentLength);
    if (parsed === "unsatisfiable") {
      await assetResp.body?.cancel();
      baseHeaders.set("Content-Range", `bytes */${contentLength}`);
      return new Response(null, { status: 416, headers: baseHeaders });
    }
    if (parsed) {
      const partLength = parsed.end - parsed.start + 1;
      baseHeaders.set("Content-Range", `bytes ${parsed.start}-${parsed.end}/${contentLength}`);
      baseHeaders.set("Content-Length", String(partLength));

      if (request.method === "HEAD" || !assetResp.body) {
        await assetResp.body?.cancel();
        return new Response(null, { status: 206, headers: baseHeaders });
      }

      const sliced = sliceByteStream(assetResp.body, parsed.start, parsed.end);
      return new Response(sliced, { status: 206, headers: baseHeaders });
    }
  }

  if (contentLength > 0) {
    baseHeaders.set("Content-Length", String(contentLength));
  }

  if (request.method === "HEAD") {
    await assetResp.body?.cancel();
    return new Response(null, { status: 200, headers: baseHeaders });
  }

  return new Response(assetResp.body, { status: 200, headers: baseHeaders });
}

function jsonResponse(
  payload: Record<string, unknown>,
  status = 200,
  extraHeaders: Record<string, string> = {},
): Response {
  return new Response(JSON.stringify(payload), {
    status,
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      "Cache-Control": "no-store",
      ...SECURITY_HEADERS,
      ...extraHeaders,
    },
  });
}

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/;

async function readLimitedBody(request: Request, limit: number): Promise<string | null> {
  const reader = request.body?.getReader();
  if (!reader) return "";

  const chunks: Uint8Array[] = [];
  let total = 0;
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    if (!value) continue;
    total += value.byteLength;
    if (total > limit) {
      await reader.cancel();
      return null;
    }
    chunks.push(value);
  }

  const bytes = new Uint8Array(total);
  let offset = 0;
  for (const chunk of chunks) {
    bytes.set(chunk, offset);
    offset += chunk.byteLength;
  }
  return new TextDecoder().decode(bytes);
}

async function handleWaitlist(request: Request, env: Env): Promise<Response> {
  if (request.method !== "POST") {
    return jsonResponse({ ok: false, error: "Method not allowed" }, 405);
  }

  const declaredLength = request.headers.get("content-length");
  if (declaredLength !== null) {
    const length = Number(declaredLength);
    if (Number.isFinite(length) && length > MAX_WAITLIST_BODY_BYTES) {
      return jsonResponse({ ok: false, error: "Request body too large." }, 413);
    }
  }

  const clientIp = request.headers.get("cf-connecting-ip") || "local";
  try {
    const rate = await env.WAITLIST_LIMIT.limit({ key: `waitlist:${clientIp}` });
    if (!rate.success) {
      // Do not log the client address; keep only the rate-limit event.
      console.log(JSON.stringify({ event: "waitlist_rate_limited" }));
      return jsonResponse(
        { ok: false, error: "Too many requests. Please wait a minute and try again." },
        429,
        { "Retry-After": "60" },
      );
    }
  } catch (err) {
    console.log(JSON.stringify({ event: "waitlist_ratelimit_fallback", error: String(err) }));
  }

  let rawBody: string | null;
  try {
    rawBody = await readLimitedBody(request, MAX_WAITLIST_BODY_BYTES);
  } catch {
    return jsonResponse({ ok: false, error: "Invalid JSON payload." }, 400);
  }
  if (rawBody === null) {
    return jsonResponse({ ok: false, error: "Request body too large." }, 413);
  }

  let parsed: unknown;
  try {
    parsed = JSON.parse(rawBody);
  } catch {
    return jsonResponse({ ok: false, error: "Invalid JSON payload." }, 400);
  }
  if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
    return jsonResponse({ ok: false, error: "Invalid JSON payload." }, 400);
  }

  const body = parsed as { email?: unknown; company?: unknown; website?: unknown };
  if (body.website !== undefined && body.website !== null && String(body.website).trim() !== "") {
    // Honeypot: pretend success without writing to D1.
    console.log(JSON.stringify({ event: "waitlist_honeypot" }));
    return jsonResponse({ ok: true, alreadyRegistered: false });
  }

  const email = typeof body.email === "string" ? body.email.trim().toLowerCase() : "";
  const company = typeof body.company === "string" ? body.company.trim().slice(0, 120) : "";

  if (!email || email.length > 160 || !EMAIL_RE.test(email)) {
    return jsonResponse({ ok: false, error: "Please enter a valid work email address." }, 400);
  }

  try {
    const res = await env.DB.prepare(
      "INSERT INTO waitlist (email, company) VALUES (?, ?) ON CONFLICT(email) DO NOTHING",
    )
      .bind(email, company || null)
      .run();

    const changes = Number(res.meta?.changes ?? 0);
    console.log(
      JSON.stringify({
        event: "waitlist_signup",
        alreadyRegistered: changes === 0,
        hasCompany: Boolean(company),
      }),
    );

    return jsonResponse({
      ok: true,
      alreadyRegistered: changes === 0,
    });
  } catch (err) {
    console.error(JSON.stringify({ event: "waitlist_db_error", error: String(err) }));
    return jsonResponse({ ok: false, error: "Unable to save right now. Please try again." }, 500);
  }
}

function withSecurityHeaders(response: Response): Response {
  const headers = new Headers(response.headers);
  for (const [key, val] of Object.entries(SECURITY_HEADERS)) {
    if (!headers.has(key)) headers.set(key, val);
  }
  return new Response(response.body, {
    status: response.status,
    statusText: response.statusText,
    headers,
  });
}

export default {
  async fetch(request: Request, env: Env): Promise<Response> {
    const url = new URL(request.url);

    if (url.hostname === "www.getrulebook.com") {
      url.hostname = "getrulebook.com";
      return Response.redirect(url.toString(), 301);
    }

    if (url.pathname === "/api/waitlist") {
      return handleWaitlist(request, env);
    }

    if (url.pathname.startsWith("/media/")) {
      return handleMedia(request, env, url.pathname);
    }

    const assetResp = await env.ASSETS.fetch(request);
    return withSecurityHeaders(assetResp);
  },
} satisfies ExportedHandler<Env>;
