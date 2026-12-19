import { AxeBuilder } from "@axe-core/playwright";
import { expect, test, type Page, type Route } from "@playwright/test";

// WC-38 accessibility pass: axe-core (WCAG 2.0/2.1 A+AA tags) against the
// five web routes with the API mocked at the browser network layer, so CI
// stays $0 and LLM-free exactly like the smoke spec. Office.js cannot run
// headless, so /word is audited in its outside-Word browser state; the Word
// bridge logic itself stays covered by the Vitest unit tests.
function overview(pending = 0) {
  return {
    playbook: {
      name: "Synthetic Playbook",
      version: "0.2.0b1",
      our_role: "vendor",
      updated_at: "2026-12-11T00:00:00Z",
      rule_count: 1,
      locked_count: 0,
      playbook_path: "playbook.yaml",
    },
    onboarding: {
      completed: true,
      tier: "profile_only",
      company_legal_name: "Synthetic Co",
      legal_notice_email: "legal@example.com",
      uploaded_docs_count: 0,
    },
    templates_count: 0,
    reviews_count: 1,
    prs: { total: pending, pending, auto_accepted: 0, approved: 0, dismissed: 0 },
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

const USAGE = {
  provider: "mock",
  model: "mock-model",
  triage_model: "",
  calls: 1,
  prompt_tokens: 10,
  completion_tokens: 5,
  total_tokens: 15,
  reasoning_tokens: 0,
  cached_tokens: 0,
  estimated_cost_usd: 0,
  cost_source: "mock",
};

const REVIEW_SUMMARY = {
  run_id: "review-1",
  created_at: "2026-12-11T00:00:00Z",
  source_name: "Sample_Northstar_Enterprise_SaaS_MSA_$250k.docx",
  output_name: "Sample_Lawyer_v2.docx",
  our_role: "vendor",
  paper_type: "customer_paper",
  deal_value: 250000,
  matched_template: "",
  template_similarity: 0,
  triage_matched_count: 4,
  review_status: "completed",
  total_batches: 1,
  completed_batches: 1,
  failed_batch_count: 0,
  failed_batches: [],
  invariant_violation_count: 0,
  invariant_violations: [],
  edit_count: 4,
  untouched_favorable_count: 1,
  risk_counts: { critical: 1, high: 1, medium: 1, low: 1 },
  usage: USAGE,
  has_ai_docx: true,
  has_ready_docx: true,
};

function record(paragraphIndex: number, clauseId: string, riskLevel: string) {
  return {
    revision_ids: [],
    comment_ids: [],
    resolved_precedents: [],
    edit: {
      paragraph_index: paragraphIndex,
      section: String(paragraphIndex + 1),
      clause_id: clauseId,
      disposition: "proposed_redline",
      target_span: "Original synthetic clause wording.",
      replacement_span: "Replacement synthetic clause wording.",
      diff_ratio: 0.2,
      internal_comment: "Why: Synthetic standard position applies.",
      external_comment: "Synthetic note to the counterparty.",
      precedent_refs: [],
      risk_level: riskLevel,
      rationale: "Synthetic rationale.",
    },
  };
}

const REVIEW_DETAIL = {
  ...REVIEW_SUMMARY,
  playbook_version: "0.2.0b1",
  records: [
    record(1, "limitation_of_liability", "critical"),
    record(2, "indemnification", "high"),
    record(3, "payment_terms", "medium"),
    record(4, "termination", "low"),
  ],
  untouched_favorable: [
    {
      paragraph_index: 9,
      section: "10",
      clause_id: "limitation_of_liability",
      disposition: "favorable",
      reason: "Synthetic favorable cap already matches the Playbook.",
    },
  ],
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

const PENDING_PR = {
  pr_id: "pr-1",
  created_at: "2026-12-11T00:00:00Z",
  status: "pending",
  rule_id: "limitation_of_liability",
  theme: "cap",
  change_type: "update_preferred",
  summary: "Synthetic suggested Playbook update.",
  proposed_patch: {
    before_span: "Unlimited liability for all claims.",
    after_span: "Aggregate liability capped at fees paid in the prior 12 months.",
    position: "Aggregate liability capped at fees paid in the prior 12 months.",
  },
  supporting_deals: ["Synthetic Deal"],
  evidence_count: 3,
  dismiss_reason: "",
};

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

async function mockApi(page: Page, withReview: boolean): Promise<void> {
  await page.route("**/appsforoffice.microsoft.com/**", (route: Route) => route.abort());
  await page.route("**/api/**", async (route: Route) => {
    const pathname = new URL(route.request().url()).pathname;
    const method = route.request().method();
    const fulfill = (body: unknown, status = 200) =>
      route.fulfill({
        status,
        contentType: "application/json",
        body: JSON.stringify(body),
      });

    if (pathname === "/api/overview" && method === "GET") return fulfill(overview(1));
    if (pathname === "/api/reviews" && method === "GET") {
      return fulfill(withReview ? [REVIEW_SUMMARY] : []);
    }
    if (pathname === "/api/reviews/review-1" && method === "GET") {
      return fulfill(REVIEW_DETAIL);
    }
    if (pathname === "/api/onboarding/profile" && method === "GET") {
      return fulfill(ONBOARDING_PROFILE);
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
    if (pathname === "/api/prs" && method === "GET") return fulfill([PENDING_PR]);
    return fulfill({ detail: `No a11y mock for ${method} ${pathname}` }, 404);
  });
}

async function expectNoAxeViolations(page: Page): Promise<void> {
  const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze();
  expect(results.violations, "axe WCAG 2.0/2.1 A+AA violations").toEqual([]);
}

test("contracts route with a completed review has no axe violations", async ({ page }) => {
  await mockApi(page, true);
  await page.goto("/");
  await expect(page.getByText("Original synthetic clause wording.").first()).toBeVisible();
  await expectNoAxeViolations(page);
});

test("new review form is keyboard operable without drag and drop", async ({ page }) => {
  await mockApi(page, false);
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Review a contract" })).toBeVisible();
  const fileInput = page.locator('input[name="file"]');
  await expect(fileInput).toBeVisible();
  await fileInput.focus();
  await expect(fileInput).toBeFocused();
  await expectNoAxeViolations(page);
});

test("onboarding route has no axe violations", async ({ page }) => {
  await mockApi(page, false);
  await page.goto("/onboarding");
  await expect(page.getByRole("heading", { name: "5-Minute Rulebook Setup" })).toBeVisible();
  await expect(page.getByRole("heading", { name: /Step 1: Connect AI Model/ })).toBeVisible();
  // Steps 2, 3, and 4 carry the hidden attribute plus a display utility class;
  // the [hidden] guard in globals.css must keep them out of view (WC-38).
  await expect(page.locator('section[aria-labelledby="step2-heading"]')).toBeHidden();
  await expect(page.locator('section[aria-labelledby="step3-heading"]')).toBeHidden();
  await expectNoAxeViolations(page);

  await page.getByRole("button", { name: "3. Historical Agreements" }).click();
  await expect(page.getByRole("heading", { name: /Step 3/ })).toBeVisible();
  await expect(page.locator('section[aria-labelledby="step1-heading"]')).toBeHidden();
  await expect(page.locator('section[aria-labelledby="step2-heading"]')).toBeHidden();
  await expectNoAxeViolations(page);
});

test("onboarding file picker shows a visible focus indicator on its label", async ({ page }) => {
  await mockApi(page, false);
  await page.goto("/onboarding");
  await page.getByRole("button", { name: "3. Historical Agreements" }).click();
  const input = page.locator(".dropzone input.visually-hidden");
  const label = page.locator(".dropzone label.btn");
  await input.focus();
  await expect(input).toBeFocused();
  const outlineWidth = await label.evaluate((el) => getComputedStyle(el).outlineWidth);
  expect(outlineWidth).not.toBe("0px");
});

test("playbook route has no axe violations", async ({ page }) => {
  await mockApi(page, false);
  await page.goto("/playbook");
  await expect(page.getByRole("heading", { name: "Synthetic Playbook" })).toBeVisible();
  await expectNoAxeViolations(page);
});

test("updates route with a pending update has no axe violations", async ({ page }) => {
  await mockApi(page, false);
  await page.goto("/prs");
  await expect(page.getByText("Synthetic suggested Playbook update.")).toBeVisible();
  await expectNoAxeViolations(page);
});

test("word route outside Word has no axe violations", async ({ page }) => {
  await mockApi(page, false);
  await page.goto("/word");
  await expect(page.getByRole("button", { name: "Open in Microsoft Word to Start" })).toBeVisible();
  await expectNoAxeViolations(page);
});
