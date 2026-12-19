import { afterEach, describe, expect, it, vi } from "vitest";
import {
  ApiError,
  createPlaybookRule,
  deletePlaybookRule,
  deleteReview,
  estimateReview,
  fetchLLMSettings,
  fetchOverview,
  fetchReviews,
  isNotFoundError,
  reviewDownloadUrl,
  saveLLMSettings,
  setRuleLockState,
  testLLMSettings,
  updatePlaybookRule,
} from "./api";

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

describe("isNotFoundError", () => {
  it("is true only for ApiError instances with status 404", () => {
    expect(isNotFoundError(new ApiError(404, "Review job not found"))).toBe(true);
    expect(isNotFoundError(new ApiError(500, "Server error"))).toBe(false);
    expect(isNotFoundError(new ApiError(400, "Bad request"))).toBe(false);
    expect(isNotFoundError(new Error("404"))).toBe(false);
    expect(isNotFoundError("not an error")).toBe(false);
    expect(isNotFoundError(null)).toBe(false);
  });
});

describe("deleteReview", () => {
  it("sends DELETE with an encoded run id and no-store caching", async () => {
    const fetchSpy = vi.fn(async () =>
      fakeResponse({ body: '{"deleted":"run/1","files_removed":true}' }),
    );
    vi.stubGlobal("fetch", fetchSpy);

    const result = await deleteReview("run/1");
    expect(result).toEqual({ deleted: "run/1", files_removed: true });
    expect(fetchSpy).toHaveBeenCalledWith("/api/reviews/run%2F1", {
      method: "DELETE",
      cache: "no-store",
    });
  });
});

describe("Playbook optimistic concurrency headers", () => {
  it("sends the loaded Playbook revision as If-Match on rule edits", async () => {
    const fetchSpy = vi.fn(async () =>
      fakeResponse({
        body: JSON.stringify({
          clause_id: "payment_terms",
          title: "Payment Terms",
          our_role: "vendor",
          lock_state: "approved",
          favorable_direction: "",
          preferred_position: "Net 30",
          standard_language: "",
          acceptable_range: [],
          walk_away_red_lines: [],
          surgical_exemplars: [],
          precedents: [],
          playbook_revision: "rev-2",
        }),
      }),
    );
    vi.stubGlobal("fetch", fetchSpy);

    await updatePlaybookRule("payment_terms", { preferred_position: "Net 30" }, "rev-1");
    const firstCall = fetchSpy.mock.calls[0] as unknown as [string, RequestInit];
    expect(new Headers(firstCall[1].headers).get("if-match")).toBe('"rev-1"');

    await setRuleLockState("payment_terms", "locked", "rev-2");
    const secondCall = fetchSpy.mock.calls[1] as unknown as [string, RequestInit];
    expect(new Headers(secondCall[1].headers).get("if-match")).toBe('"rev-2"');
  });

  it("sends If-Match on create/delete and omits it when no revision is known", async () => {
    const fetchSpy = vi.fn(async () =>
      fakeResponse({
        body: JSON.stringify({
          version: "0.2.0b1",
          name: "Synthetic",
          our_role: "vendor",
          updated_at: "",
          rules: [],
        }),
      }),
    );
    vi.stubGlobal("fetch", fetchSpy);

    const rule = {
      clause_id: "publicity",
      title: "Publicity",
      our_role: "vendor" as const,
      lock_state: "draft" as const,
      preferred_position: "Mutual consent.",
      standard_language: "",
      favorable_direction: "",
      acceptable_range: [],
      walk_away_red_lines: [],
      surgical_exemplars: [],
      precedents: [],
    };
    await createPlaybookRule(rule, "rev-create");
    const createCall = fetchSpy.mock.calls[0] as unknown as [string, RequestInit];
    expect(new Headers(createCall[1].headers).get("if-match")).toBe('"rev-create"');

    await deletePlaybookRule("publicity", false, "rev-delete");
    const deleteCall = fetchSpy.mock.calls[1] as unknown as [string, RequestInit];
    expect(new Headers(deleteCall[1].headers).get("if-match")).toBe('"rev-delete"');

    await deletePlaybookRule("publicity", false);
    const unconditional = fetchSpy.mock.calls[2] as unknown as [string, RequestInit];
    expect(new Headers(unconditional[1].headers).get("if-match")).toBeNull();
  });
});

describe("LLM settings helpers", () => {
  it("fetches, saves, and tests LLM settings via /api/settings/llm", async () => {
    const fetchSpy = vi.fn(async () =>
      fakeResponse({ body: '{"provider":"openrouter","ok":true,"has_key":true}' }),
    );
    vi.stubGlobal("fetch", fetchSpy);

    await fetchLLMSettings();
    expect(fetchSpy).toHaveBeenNthCalledWith(1, "/api/settings/llm", { cache: "no-store" });

    await saveLLMSettings({
      provider: "openrouter",
      model: "meta/muse-ember-1.1",
      openrouter_zdr: true,
      reasoning_effort: "max",
      ollama_base_url: "http://localhost:11434",
    });
    const saveCall = fetchSpy.mock.calls[1] as unknown as [string, RequestInit];
    expect(saveCall[0]).toBe("/api/settings/llm");
    expect(saveCall[1].method).toBe("PUT");

    await testLLMSettings({ provider: "ollama", model: "llama3.1:8b" });
    const testCall = fetchSpy.mock.calls[2] as unknown as [string, RequestInit];
    expect(testCall[0]).toBe("/api/settings/llm/test");
    expect(testCall[1].method).toBe("POST");
  });
});
