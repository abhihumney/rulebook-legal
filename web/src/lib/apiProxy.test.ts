import { describe, expect, it, vi } from "vitest";
import {
  buildProxyRequestHeaders,
  buildProxyResponseHeaders,
  buildUpstreamUrl,
  proxyApiRequest,
} from "./apiProxy";

const SYNTHETIC_KEY = "wc53-synthetic-proxy-key";

describe("buildUpstreamUrl", () => {
  it("joins encoded segments and preserves the query string", () => {
    expect(buildUpstreamUrl("http://api:8000/", ["reviews", "run/1", "download"], "?kind=x")).toBe(
      "http://api:8000/api/reviews/run%2F1/download?kind=x",
    );
  });

  it("falls back to the local API default when unset or blank", () => {
    expect(buildUpstreamUrl(undefined, ["overview"], "")).toBe(
      "http://127.0.0.1:8000/api/overview",
    );
    expect(buildUpstreamUrl("  ", ["overview"], "")).toBe("http://127.0.0.1:8000/api/overview");
  });
});

describe("buildProxyRequestHeaders", () => {
  it("injects the server key and strips client-supplied credentials and hop-by-hop headers", () => {
    const incoming = new Headers({
      "Content-Type": "application/json",
      Authorization: "Bearer client-supplied",
      "X-API-Key": "client-supplied",
      Cookie: "session=synthetic",
      Host: "example.test",
      Connection: "keep-alive",
    });
    const headers = buildProxyRequestHeaders(incoming, SYNTHETIC_KEY);
    expect(headers.get("x-api-key")).toBe(SYNTHETIC_KEY);
    expect(headers.get("authorization")).toBeNull();
    expect(headers.get("cookie")).toBeNull();
    expect(headers.get("host")).toBeNull();
    expect(headers.get("connection")).toBeNull();
    expect(headers.get("content-type")).toBe("application/json");
  });

  it("strips client-supplied forwarding headers so the API cannot be told who the client is", () => {
    const incoming = new Headers({
      "X-Forwarded-For": "203.0.113.99",
      Forwarded: "for=203.0.113.99;proto=https",
      "X-Real-IP": "203.0.113.99",
      "X-Forwarded-Host": "attacker.example",
      "X-Forwarded-Proto": "https",
      "Content-Type": "application/json",
    });
    const headers = buildProxyRequestHeaders(incoming, SYNTHETIC_KEY);
    expect(headers.get("x-forwarded-for")).toBeNull();
    expect(headers.get("forwarded")).toBeNull();
    expect(headers.get("x-real-ip")).toBeNull();
    expect(headers.get("x-forwarded-host")).toBeNull();
    expect(headers.get("x-forwarded-proto")).toBeNull();
    expect(headers.get("content-type")).toBe("application/json");
  });

  it("sends no auth header when no server key is configured", () => {
    const incoming = new Headers({ "X-API-Key": "client-supplied" });
    expect(buildProxyRequestHeaders(incoming, undefined).get("x-api-key")).toBeNull();
    expect(buildProxyRequestHeaders(incoming, "   ").get("x-api-key")).toBeNull();
    expect(buildProxyRequestHeaders(incoming, "").get("x-api-key")).toBeNull();
  });
});

describe("buildProxyResponseHeaders", () => {
  it("forwards content and rate-limit headers but not hop-by-hop or length headers", () => {
    const upstream = new Headers({
      "Content-Type": "application/json",
      "Content-Length": "42",
      Connection: "keep-alive",
      "Retry-After": "12",
      "WWW-Authenticate": "Bearer",
    });
    const headers = buildProxyResponseHeaders(upstream);
    expect(headers.get("content-type")).toBe("application/json");
    expect(headers.get("retry-after")).toBe("12");
    expect(headers.get("www-authenticate")).toBe("Bearer");
    expect(headers.get("content-length")).toBeNull();
    expect(headers.get("connection")).toBeNull();
  });
});

describe("proxyApiRequest", () => {
  it("forwards method, URL, and the injected key, and returns status and body", async () => {
    const fetchFn = vi.fn(async () =>
      Response.json({ detail: "nope" }, { status: 429, headers: { "Retry-After": "30" } }),
    );
    const request = new Request("http://web.test/api/reviews/start?x=1", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({}),
      // Node's fetch types dislike a body on a manually built Request with
      // an explicit duplex; the proxy streams `request.body` itself.
      duplex: "half",
    } as RequestInit);
    const res = await proxyApiRequest(request, ["reviews", "start"], {
      apiUrl: "http://api:8000",
      apiKey: SYNTHETIC_KEY,
      fetchFn: fetchFn as typeof fetch,
    });
    expect(res.status).toBe(429);
    expect(res.headers.get("retry-after")).toBe("30");
    await expect(res.json()).resolves.toEqual({ detail: "nope" });

    const [url, init] = fetchFn.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe("http://api:8000/api/reviews/start?x=1");
    expect(init.method).toBe("POST");
    expect(new Headers(init.headers).get("x-api-key")).toBe(SYNTHETIC_KEY);
    expect((init as { duplex?: string }).duplex).toBe("half");
  });

  it("returns a generic 502 without the key or upstream detail when the API is unreachable", async () => {
    const fetchFn = vi.fn(async () => {
      throw new Error(`connect failed using ${SYNTHETIC_KEY}`);
    });
    const request = new Request("http://web.test/api/overview");
    const res = await proxyApiRequest(request, ["overview"], {
      apiUrl: "http://api:8000",
      apiKey: SYNTHETIC_KEY,
      fetchFn: fetchFn as typeof fetch,
    });
    expect(res.status).toBe(502);
    const text = await res.text();
    expect(text).toContain("could not be reached");
    expect(text).not.toContain(SYNTHETIC_KEY);
    expect(text).not.toContain("connect failed");
  });
});
