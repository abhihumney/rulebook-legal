import type {
  CompanyProfile,
  LLMSettingsResponse,
  LLMSettingsUpdatePayload,
  LLMTestPayload,
  LLMTestResponse,
  OnboardingCompleteResponse,
  OnboardingJobStatus,
  OnboardingProfileResponse,
  OverviewResponse,
  Playbook,
  PlaybookPR,
  PlaybookRule,
  ReviewDetail,
  ReviewEstimate,
  ReviewJobStatus,
  ReviewSummary,
  TemplateSummary,
} from "./types";

export class ApiError extends Error {
  status: number;
  payload: Record<string, unknown>;

  constructor(status: number, message: string, payload: Record<string, unknown> = {}) {
    super(message);
    this.status = status;
    this.payload = payload;
  }
}

export function isNotFoundError(error: unknown): boolean {
  return error instanceof ApiError && error.status === 404;
}

function revisionHeaders(revision?: string): Record<string, string> {
  return revision ? { "If-Match": `"${revision}"` } : {};
}

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    ...init,
    cache: "no-store",
  });
  const text = await res.text();
  let data: Record<string, unknown> = {};
  if (text) {
    try {
      data = JSON.parse(text) as Record<string, unknown>;
    } catch {
      data = { detail: text };
    }
  }
  if (!res.ok) {
    const detail = typeof data.detail === "string" ? data.detail : `Request failed (${res.status})`;
    throw new ApiError(res.status, detail, data);
  }
  return data as unknown as T;
}

export function fetchOverview(): Promise<OverviewResponse> {
  return requestJson<OverviewResponse>("/api/overview");
}

export function fetchReviews(): Promise<ReviewSummary[]> {
  return requestJson<ReviewSummary[]>("/api/reviews");
}

export function fetchReviewDetail(runId: string): Promise<ReviewDetail> {
  return requestJson<ReviewDetail>(`/api/reviews/${encodeURIComponent(runId)}`);
}

export function estimateReview(formData: FormData): Promise<ReviewEstimate> {
  return requestJson<ReviewEstimate>("/api/reviews/estimate", {
    method: "POST",
    body: formData,
  });
}

export function uploadAndReview(formData: FormData): Promise<ReviewDetail> {
  return requestJson<ReviewDetail>("/api/reviews/upload", {
    method: "POST",
    body: formData,
  });
}

export function startReviewJob(formData: FormData): Promise<ReviewJobStatus> {
  return requestJson<ReviewJobStatus>("/api/reviews/start", {
    method: "POST",
    body: formData,
  });
}

export function fetchReviewJob(jobId: string): Promise<ReviewJobStatus> {
  return requestJson<ReviewJobStatus>(`/api/reviews/jobs/${encodeURIComponent(jobId)}`);
}

export function reviewDownloadUrl(
  runId: string,
  kind: "ai_v1" | "customer_ready" | "manifest",
): string {
  return `/api/reviews/${encodeURIComponent(runId)}/download/${kind}`;
}

export function deleteReview(runId: string): Promise<{ deleted: string; files_removed: boolean }> {
  return requestJson(`/api/reviews/${encodeURIComponent(runId)}`, {
    method: "DELETE",
  });
}

export function uploadLawyerFeedback(
  runId: string,
  formData: FormData,
): Promise<{
  run_id: string;
  feedback_count: number;
  prs_generated: number;
  auto_accepted_count?: number;
  pending_count?: number;
  prs: PlaybookPR[];
}> {
  return requestJson(`/api/reviews/${encodeURIComponent(runId)}/feedback`, {
    method: "POST",
    body: formData,
  });
}

export interface WordClauseFeedbackPayload {
  paragraph_index: number;
  clause_id?: string;
  action: "modified" | "rejected";
  target_span?: string;
  ai_replacement_span?: string;
  lawyer_replacement_span?: string;
}

export function submitWordInlineFeedback(
  runId: string,
  payload: { deal_name?: string; edits: WordClauseFeedbackPayload[] },
): Promise<{
  run_id: string;
  captured_count: number;
  prs_generated: number;
  auto_accepted_count: number;
  pending_count: number;
  prs: PlaybookPR[];
}> {
  return requestJson(`/api/reviews/${encodeURIComponent(runId)}/word-feedback`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function fetchPlaybook(): Promise<Playbook> {
  return requestJson<Playbook>("/api/playbook");
}

export function createPlaybookRule(rule: PlaybookRule, revision?: string): Promise<Playbook> {
  return requestJson<Playbook>("/api/playbook/rules", {
    method: "POST",
    headers: { "Content-Type": "application/json", ...revisionHeaders(revision) },
    body: JSON.stringify(rule),
  });
}

export function updatePlaybookRule(
  clauseId: string,
  rule: Partial<PlaybookRule> & { force?: boolean },
  revision?: string,
): Promise<PlaybookRule> {
  return requestJson<PlaybookRule>(`/api/playbook/rules/${encodeURIComponent(clauseId)}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json", ...revisionHeaders(revision) },
    body: JSON.stringify(rule),
  });
}

export function setRuleLockState(
  clauseId: string,
  lockState: "draft" | "approved" | "locked",
  revision?: string,
): Promise<PlaybookRule> {
  return requestJson<PlaybookRule>(`/api/playbook/rules/${encodeURIComponent(clauseId)}/lock`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json", ...revisionHeaders(revision) },
    body: JSON.stringify({ lock_state: lockState }),
  });
}

export function deletePlaybookRule(
  clauseId: string,
  force = false,
  revision?: string,
): Promise<{ deleted: string; playbook_revision?: string }> {
  return requestJson(
    `/api/playbook/rules/${encodeURIComponent(clauseId)}?force=${force ? "true" : "false"}`,
    { method: "DELETE", headers: revisionHeaders(revision) },
  );
}

export function fetchTemplates(): Promise<TemplateSummary[]> {
  return requestJson<TemplateSummary[]>("/api/templates");
}

export function uploadTemplate(formData: FormData, revision?: string): Promise<TemplateSummary> {
  return requestJson<TemplateSummary>("/api/templates/upload", {
    method: "POST",
    headers: revisionHeaders(revision),
    body: formData,
  });
}

export function deleteTemplate(templateId: string): Promise<{ deleted: string }> {
  return requestJson(`/api/templates/${encodeURIComponent(templateId)}`, {
    method: "DELETE",
  });
}

export function fetchPRs(
  status?: "pending" | "auto_accepted" | "approved" | "dismissed",
  ruleId?: string,
): Promise<PlaybookPR[]> {
  const params = new URLSearchParams();
  if (status) params.set("status", status);
  if (ruleId) params.set("rule_id", ruleId);
  const q = params.toString() ? `?${params.toString()}` : "";
  return requestJson<PlaybookPR[]>(`/api/prs${q}`);
}

export function consolidatePRs(useLlm = false): Promise<{
  before_count: number;
  after_count: number;
  merged_count: number;
  cleaned_noise_count: number;
  auto_accepted_count: number;
}> {
  return requestJson("/api/prs/consolidate", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ use_llm: useLlm }),
  });
}

export function approvePR(
  prId: string,
  opts: { force?: boolean; edited_patch?: Record<string, unknown> } = {},
): Promise<{ pr: PlaybookPR; playbook_updated_at: string; rule_count: number }> {
  return requestJson(`/api/prs/${encodeURIComponent(prId)}/approve`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(opts),
  });
}

export function revertPR(
  prId: string,
  force = false,
): Promise<{ pr: PlaybookPR; playbook_updated_at: string; rule_count: number }> {
  return requestJson(`/api/prs/${encodeURIComponent(prId)}/revert`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ force }),
  });
}

export function dismissPR(prId: string, reason: string): Promise<{ pr: PlaybookPR }> {
  return requestJson(`/api/prs/${encodeURIComponent(prId)}/dismiss`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ reason }),
  });
}

export function fetchOnboardingProfile(): Promise<OnboardingProfileResponse> {
  return requestJson<OnboardingProfileResponse>("/api/onboarding/profile");
}

export function saveOnboardingProfile(
  profile: CompanyProfile & { apply_to_playbook?: boolean; playbook_mode?: "merge" | "replace" },
): Promise<{
  profile: CompanyProfile;
  playbook_rule_count: number;
  playbook_summary: Record<string, number>;
}> {
  return requestJson("/api/onboarding/profile", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(profile),
  });
}

export function completeOnboarding(formData: FormData): Promise<OnboardingCompleteResponse> {
  return requestJson<OnboardingCompleteResponse>("/api/onboarding/complete", {
    method: "POST",
    body: formData,
  });
}

export function startOnboardingJob(formData: FormData): Promise<OnboardingJobStatus> {
  return requestJson<OnboardingJobStatus>("/api/onboarding/start", {
    method: "POST",
    body: formData,
  });
}

export function fetchOnboardingJob(jobId: string): Promise<OnboardingJobStatus> {
  return requestJson<OnboardingJobStatus>(`/api/onboarding/jobs/${encodeURIComponent(jobId)}`);
}

export function deleteOnboardingDoc(
  docId: string,
): Promise<{ deleted: string; remaining_count: number }> {
  return requestJson(`/api/onboarding/docs/${encodeURIComponent(docId)}`, {
    method: "DELETE",
  });
}

export function fetchLLMSettings(): Promise<LLMSettingsResponse> {
  return requestJson<LLMSettingsResponse>("/api/settings/llm");
}

export function saveLLMSettings(payload: LLMSettingsUpdatePayload): Promise<LLMSettingsResponse> {
  return requestJson<LLMSettingsResponse>("/api/settings/llm", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function testLLMSettings(payload?: LLMTestPayload): Promise<LLMTestResponse> {
  return requestJson<LLMTestResponse>("/api/settings/llm/test", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload ?? {}),
  });
}
