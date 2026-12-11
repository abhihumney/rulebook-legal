import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, estimateReview, fetchOverview, fetchReviews, reviewDownloadUrl } from "./api";

interface FakeResponseInit {
  status?: number;
  body: string;
}

function fakeResponse({ status = 200, body }: FakeResponseInit): Response {
  const ok = status >= 200 && status < 300;
  return {
    ok,
    status,
    text: async () => body,
  } as Response;
}

afterEach(() => {
  vi.restoreAllMocks();
  delete (globalThis as { fetch?: unknown }).fetch;
});

describe("requestJson via exported helpers", () => {
  it("fetches and parses the overview with no-store caching", async () => {
    const fetchSpy = vi.fn(async () => fakeResponse({ body: '{"playbook":{"rule_count":3}}' }));
    vi.stubGlobal("fetch", fetchSpy);

    const data = await fetchOverview();
    expect(data.playbook.rule_count).toBe(3);
    expect(fetchSpy).toHaveBeenCalledWith("/api/overview", { cache: "no-store" });
  });

  it("throws ApiError with the server detail and payload on HTTP errors", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        fakeResponse({
          status: 429,
          body: '{"detail":"Too many review starts. Try again later."}',
        }),
      ),
    );

    await expect(fetchReviews()).rejects.toMatchObject({
      name: "Error",
      status: 429,
      message: "Too many review starts. Try again later.",
    });
    await expect(fetchReviews()).rejects.toBeInstanceOf(ApiError);
  });

  it("uses the raw body as the detail when the error response is not JSON", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => fakeResponse({ status: 502, body: "Bad gateway from proxy" })),
    );
    await expect(fetchOverview()).rejects.toMatchObject({
      status: 502,
      message: "Bad gateway from proxy",
    });
  });

  it("posts FormData to the estimate endpoint", async () => {
    const fetchSpy = vi.fn(async () =>
      fakeResponse({ body: '{"estimated_clauses":12,"estimated_cost_usd":0.123}' }),
    );
    vi.stubGlobal("fetch", fetchSpy);

    const fd = new FormData();
    fd.append("paper_type", "auto");
    const estimate = await estimateReview(fd);
    expect(estimate.estimated_clauses).toBe(12);
    const [url, init] = fetchSpy.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe("/api/reviews/estimate");
    expect(init.method).toBe("POST");
    expect(init.body).toBe(fd);
  });
});

describe("reviewDownloadUrl", () => {
  it("encodes the run id and appends the download kind", () => {
    expect(reviewDownloadUrl("run/1", "ai_v1")).toBe("/api/reviews/run%2F1/download/ai_v1");
    expect(reviewDownloadUrl("abc123", "customer_ready")).toBe(
      "/api/reviews/abc123/download/customer_ready",
    );
  });
});
