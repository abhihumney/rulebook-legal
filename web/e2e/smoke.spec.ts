import path from "node:path";
import { expect, test, type Page, type Route } from "@playwright/test";

// WC-37 browser smoke: the API is fully mocked at the browser network layer,
// so this runs at $0 with no backend and no LLM calls. Office.js itself
// cannot run headless; Word bridge logic is covered by the Vitest unit
// tests in src/lib instead.
const SAMPLE_DOCX = path.resolve(
  __dirname,
  "../../examples/Sample_Northstar_Enterprise_SaaS_MSA_$250k.docx",
);
const SAMPLE_NAME = path.basename(SAMPLE_DOCX);

function overview(emptyDb: boolean) {
  return {
    playbook: {
      name: "Synthetic Playbook",
      version: "0.2.0b1",
      our_role: "vendor",
      updated_at: "2026-12-11T00:00:00Z",
      rule_count: emptyDb ? 0 : 1,
      locked_count: 0,
      playbook_path: "playbook.yaml",
    },
    onboarding: {
      completed: !emptyDb,
      tier: emptyDb ? "none" : "profile_only",
      company_legal_name: emptyDb ? "" : "Synthetic Co",
      legal_notice_email: emptyDb ? "" : "legal@example.com",
      uploaded_docs_count: 0,
    },
    templates_count: 0,
    reviews_count: 0,
    prs: { total: 0, pending: 0, auto_accepted: 0, approved: 0, dismissed: 0 },
    drive: { last_sync_at: "", inbox_items: 0 },
    llm: {
      provider: "mock",
      model: "mock-model",
      triage_model: "",
      configured: true,
      has_key: true,
      openrouter_zdr: true,
      reasoning_effort: "low",
    },
  };
}

const ONBOARDING_PROFILE = {
  configured: false,
  profile: {
    company_legal_name: "",
    our_role: "vendor",
    legal_notice_email: "",
    preferred_governing_law: "Delaware",
    acceptable_venues: ["California", "New York"],
    exclude_un_cisg: true,
    liability_cap: "1x 12-month fees",
    super_cap: "2x 12-month fees (max $1M) for security/indemnity",
    insurance_cgl_limit: "$1M per occurrence / $2M aggregate",
    insurance_cyber_eo_limit: "$5M Cyber & Tech E&O",
    payment_terms_preferred: "Net 30",
    payment_terms_fallback: "Net 60",
    billing_cadence: "Annual in advance",
    security_certifications: ["SOC 2 Type II"],
    no_llm_training_on_customer_data: true,
    retain_anonymized_telemetry: true,
    sla_uptime: "99.9%",
    support_response_standard: "4 business hours",
    support_response_paid: "1 hour (Paid Platinum)",
    sla_credit_cap: "10%-25% of monthly subscription fees",
    onboarding_completed: false,
    onboarding_tier: "none",
    uploaded_docs_count: 0,
    updated_at: "",
  },
  docs: [],
  playbook_rule_count: 0,
};

const PLAYBOOK_RULE = {
  clause_id: "limitation_of_liability",
  title: "Limitation of Liability",
  our_role: "vendor",
  lock_state: "approved",
  favorable_direction: "A cap above the standard position is already favorable.",
  preferred_position: "Cap aggregate liability at fees paid in the prior 12 months.",
  standard_language: "In no event shall aggregate liability exceed fees paid.",
  acceptable_range: [],
  walk_away_red_lines: ["Uncapped general liability"],
  surgical_exemplars: [],
  precedents: [],
};

interface MockApiOptions {
  reviewDetail?: Record<string, unknown>;
}

async function mockApi(page: Page, emptyDb: boolean, options: MockApiOptions = {}): Promise<void> {
  const reviewDetail = options.reviewDetail;
  await page.route("**/api/**", async (route: Route) => {
    const pathname = new URL(route.request().url()).pathname;
    const method = route.request().method();
    const fulfill = (body: unknown, status = 200) =>
      route.fulfill({
        status,
        contentType: "application/json",
        body: JSON.stringify(body),
      });

    if (pathname === "/api/overview" && method === "GET") return fulfill(overview(emptyDb));
    if (pathname === "/api/reviews" && method === "GET") {
      return fulfill(reviewDetail ? [reviewDetail] : []);
    }
    if (
      reviewDetail &&
      pathname === `/api/reviews/${String(reviewDetail.run_id)}` &&
      method === "GET"
    ) {
      return fulfill(reviewDetail);
    }
    if (pathname === "/api/onboarding/profile" && method === "GET") {
      return fulfill(ONBOARDING_PROFILE);
    }
    if (pathname === "/api/reviews/estimate" && method === "POST") {
      return fulfill({
        filename: SAMPLE_NAME,
        customer_ready_filename: "Sample_Customer_Ready.docx",
        deal_value: 250000,
        detected_paper_type: "customer_paper",
        matched_template: "",
        template_similarity: 0,
        paragraph_count: 42,
        estimated_clauses: 12,
        estimated_calls: 3,
        estimated_cost_usd: 0.123,
      });
    }
    if (pathname === "/api/playbook" && method === "GET") {
      return fulfill({
        version: "0.2.0b1",
        name: "Synthetic Playbook",
        our_role: "vendor",
        updated_at: "2026-12-11T00:00:00Z",
        rules: [PLAYBOOK_RULE],
      });
    }
    if (pathname === "/api/templates" && method === "GET") return fulfill([]);
    if (pathname === "/api/settings/llm" && method === "GET") {
      return fulfill({
        provider: "openrouter",
        model: "google/gemini-3.5-flash-lite",
        has_key: false,
        key_hint: "",
        key_source: "none",
        configured: false,
        requires_key: true,
        openrouter_zdr: true,
        reasoning_effort: "low",
        ollama_base_url: "http://localhost:11434",
        source: "env",
        provider_key_hints: {
          openrouter: { has_key: false, key_hint: "", source: "none" },
          anthropic: { has_key: false, key_hint: "", source: "none" },
          openai: { has_key: false, key_hint: "", source: "none" },
          gemini: { has_key: false, key_hint: "", source: "none" },
          meta: { has_key: false, key_hint: "", source: "none" },
        },
      });
    }
    return fulfill({ detail: `No Playwright mock for ${method} ${pathname}` }, 404);
  });
}

test("redirects to onboarding on an empty database", async ({ page }) => {
  await mockApi(page, true);
  await page.goto("/");
  await expect(page).toHaveURL(/\/onboarding$/);
  await expect(page.getByRole("heading", { name: "5-Minute Rulebook Setup" })).toBeVisible();
});

test("uploads the synthetic sample and the estimate endpoint responds", async ({ page }) => {
  await mockApi(page, false);
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Review a contract" })).toBeVisible();

  await page.locator('input[name="file"]').setInputFiles(SAMPLE_DOCX);
  await expect(page.getByText(`Ready: ${SAMPLE_NAME}`)).toBeVisible();

  await page.getByRole("button", { name: "Preview Cost & Start Review" }).click();

  const dialog = page.locator("dialog[open]");
  await expect(dialog).toBeVisible();
  await expect(dialog).toContainText("Ready to review this contract?");
  await expect(dialog).toContainText("~$0.123");
  await expect(dialog).toContainText("Clauses to Check");
});

test("renders playbook rules on the playbook page", async ({ page }) => {
  await mockApi(page, false);
  await page.goto("/playbook");

  await expect(page.getByRole("heading", { name: "Synthetic Playbook" })).toBeVisible();
  await expect(page.getByRole("button", { name: /Limitation of Liability/ })).toBeVisible();
  // The hidden Add Policy dialog carries the same label; the first match is
  // the selected rule's editor.
  await expect(page.getByLabel("Our Standard Position").first()).toHaveValue(
    "Cap aggregate liability at fees paid in the prior 12 months.",
  );
  await expect(page.getByText("Uncapped general liability")).toBeVisible();
});

const DROPPED_EDIT_REVIEW = {
  run_id: "run-withheld-edit",
  created_at: "2026-12-14T00:00:00Z",
  source_name: "Synthetic_Withheld_Edit_$250k.docx",
  output_name: "Synthetic_Withheld_Edit_AI_v1.docx",
  our_role: "vendor",
  paper_type: "customer_paper",
  deal_value: 250000,
  matched_template: "",
  template_similarity: 0,
  triage_matched_count: 0,
  review_status: "completed",
  total_batches: 1,
  completed_batches: 1,
  failed_batch_count: 0,
  failed_batches: [],
  invariant_violation_count: 0,
  invariant_violations: [],
  dropped_edit_count: 1,
  dropped_edits: [
    {
      paragraph_index: 2,
      clause_id: "limitation_of_liability",
      section: "17.3",
      kind: "inverted_super_cap",
      detail: "The proposed super-cap is now below the general liability cap.",
      target_span: "$5,000,000",
      replacement_span: "$1,000,000",
      rationale: "Bound the exceptions cap below the general cap.",
    },
  ],
  edit_count: 0,
  untouched_favorable_count: 0,
  risk_counts: { critical: 0, high: 0, medium: 0, low: 0 },
  usage: {
    provider: "mock",
    model: "mock-llm",
    triage_model: "",
    calls: 0,
    prompt_tokens: 0,
    completion_tokens: 0,
    total_tokens: 0,
    reasoning_tokens: 0,
    estimated_cost_usd: 0,
    cost_source: "estimated_table",
  },
  has_ai_docx: false,
  has_ready_docx: false,
  playbook_version: "0.2.0b1",
  records: [],
  untouched_favorable: [],
};

test("dashboard shows withheld edits with clause, violation, and proposed wording", async ({
  page,
}) => {
  await mockApi(page, false, { reviewDetail: DROPPED_EDIT_REVIEW });
  await page.goto("/");

  const warning = page.getByRole("alert").filter({ hasText: /withheld by the invariant policy/i });
  await expect(warning).toBeVisible();
  await expect(warning).toContainText("1 edit withheld by the invariant policy");
  await expect(warning).toContainText("Limitation of Liability");
  await expect(warning).toContainText("inverted_super_cap");
  await expect(warning).toContainText("$5,000,000");
  await expect(warning).toContainText("$1,000,000");
  await expect(warning).toContainText("Bound the exceptions cap below the general cap.");
  await expect(warning).toContainText("below the general liability cap");
});

test("Word taskpane shows the withheld-edit warning for a loaded review", async ({ page }) => {
  await mockApi(page, false, { reviewDetail: DROPPED_EDIT_REVIEW });
  await page.goto("/word");
  await page.getByText("Advanced Options & Past Reviews", { exact: true }).click();
  await page.getByLabel(/Load Past Review/).selectOption("run-withheld-edit");

  const warning = page.getByRole("alert").filter({ hasText: /withheld by the invariant policy/i });
  await expect(warning).toBeVisible();
  await expect(warning).toContainText("Limitation of Liability");
  await expect(warning).toContainText("$5,000,000");
  await expect(warning).toContainText("Bound the exceptions cap below the general cap.");
});
