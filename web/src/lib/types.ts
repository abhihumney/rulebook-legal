export interface OverviewResponse {
  playbook: {
    name: string;
    version: string;
    our_role: "vendor" | "customer";
    updated_at: string;
    rule_count: number;
    locked_count: number;
  };
  onboarding?: {
    completed: boolean;
    tier: OnboardingTier;
    company_legal_name: string;
    legal_notice_email: string;
    uploaded_docs_count: number;
  };
  templates_count: number;
  reviews_count: number;
  prs: {
    total: number;
    pending: number;
    auto_accepted?: number;
    approved: number;
    dismissed: number;
  };
  drive: {
    last_sync_at: string;
    inbox_items: number;
  };
  llm: {
    provider: string;
    model: string;
    triage_model: string;
    configured?: boolean;
    has_key?: boolean;
    openrouter_zdr?: boolean;
    reasoning_effort?: string;
  };
}

export type LLMProvider = "openrouter" | "anthropic" | "openai" | "gemini" | "meta" | "ollama";
export type ReasoningEffort = "low" | "medium" | "high" | "max";

export interface ProviderKeyHint {
  has_key: boolean;
  key_hint: string;
  source: "ui" | "env" | "none";
}

export interface LLMSettingsResponse {
  provider: LLMProvider;
  model: string;
  has_key: boolean;
  key_hint: string;
  key_source: "ui" | "env" | "none";
  configured: boolean;
  requires_key: boolean;
  openrouter_zdr: boolean;
  reasoning_effort: ReasoningEffort;
  ollama_base_url: string;
  source: "ui" | "env";
  provider_key_hints: Record<string, ProviderKeyHint>;
}

export interface LLMSettingsUpdatePayload {
  provider: LLMProvider;
  model: string;
  api_key?: string;
  clear_api_key?: boolean;
  openrouter_zdr: boolean;
  reasoning_effort: ReasoningEffort;
  ollama_base_url: string;
}

export interface LLMTestPayload {
  provider?: LLMProvider;
  model?: string;
  api_key?: string;
  openrouter_zdr?: boolean;
  reasoning_effort?: ReasoningEffort;
  ollama_base_url?: string;
}

export interface LLMTestResponse {
  ok: boolean;
  provider: string;
  model: string;
  zdr_active: boolean;
  latency_ms: number;
  message: string;
  error_code: string;
}

export interface LLMUsage {
  provider: string;
  model: string;
  triage_model: string;
  calls: number;
  prompt_tokens: number;
  completion_tokens: number;
  total_tokens: number;
  reasoning_tokens: number;
  cached_tokens?: number;
  estimated_cost_usd: number;
  cost_source: string;
}

export interface RiskCounts {
  critical: number;
  high: number;
  medium: number;
  low: number;
}

export interface FailedBatchNote {
  clause_id: string;
  clause_count: number;
  error_code: string;
  error_message: string;
}

export interface InvariantViolation {
  kind: string;
  paragraph_indices: number[];
  detail: string;
}

export interface DroppedEdit {
  paragraph_index: number;
  clause_id: string;
  section?: string;
  kind: string;
  detail: string;
  target_span?: string;
  replacement_span?: string;
  rationale?: string;
}

export interface ReviewSummary {
  run_id: string;
  created_at: string;
  source_name: string;
  output_name: string;
  our_role: "vendor" | "customer";
  paper_type: "customer_paper" | "our_paper";
  deal_value: number | null;
  matched_template: string;
  template_similarity: number;
  triage_matched_count: number;
  review_status?: "completed" | "incomplete";
  total_batches?: number;
  completed_batches?: number;
  failed_batch_count?: number;
  failed_batches?: FailedBatchNote[];
  invariant_violation_count?: number;
  invariant_violations?: InvariantViolation[];
  dropped_edit_count?: number;
  dropped_edits?: DroppedEdit[];
  edit_count: number;
  untouched_favorable_count: number;
  risk_counts: RiskCounts;
  usage: LLMUsage;
  has_ai_docx: boolean;
  has_ready_docx: boolean;
}

export interface ResolvedPrecedentLink {
  label: string;
  url: string;
}

export interface ReviewRecord {
  revision_ids: string[];
  comment_ids: string[];
  resolved_precedents?: ResolvedPrecedentLink[];
  edit: {
    paragraph_index: number;
    section: string;
    clause_id: string;
    disposition: string;
    target_span: string;
    replacement_span: string;
    diff_ratio: number;
    is_table_cell?: boolean;
    table_group?: string;
    internal_comment: string;
    external_comment: string;
    precedent_refs: string[];
    risk_level: "low" | "medium" | "high" | "critical";
    rationale: string;
  };
}

export interface UntouchedClause {
  paragraph_index: number;
  section: string;
  clause_id: string;
  disposition: string;
  reason: string;
}

export interface ReviewDetail extends ReviewSummary {
  playbook_version: string;
  records: ReviewRecord[];
  untouched_favorable: UntouchedClause[];
}

export interface ReviewEstimate {
  filename: string;
  customer_ready_filename: string;
  deal_value: number | null;
  detected_paper_type: "customer_paper" | "our_paper";
  matched_template: string;
  template_similarity: number;
  paragraph_count: number;
  estimated_clauses: number;
  estimated_calls: number;
  estimated_cost_usd: number;
  estimated_seconds_min?: number;
  estimated_seconds_max?: number;
}

export interface ReviewJobStep {
  id: string;
  label: string;
  status: "pending" | "active" | "done" | "failed";
  detail?: string;
}

export interface LiveEditPreview {
  paragraph_index: number;
  section: string;
  clause_id: string;
  risk_level: "low" | "medium" | "high" | "critical";
  target_span: string;
  replacement_span: string;
  rationale: string;
  external_comment: string;
  internal_comment: string;
}

export interface ReviewJobStatus {
  job_id: string;
  status: "running" | "completed" | "incomplete" | "failed";
  filename: string;
  stage: string;
  progress_pct?: number;
  steps?: ReviewJobStep[];
  live_edits?: LiveEditPreview[];
  live_edit_count?: number;
  started_at: string;
  completed_at?: string;
  run_id?: string;
  detail?: ReviewDetail | null;
  error?: string;
}

export interface FallbackBand {
  condition: string;
  position: string;
  max_limit: string;
}

export interface SurgicalExemplar {
  before_span: string;
  after_span: string;
  diff_words?: number;
  source_deal?: string;
  notes?: string;
}

export interface PrecedentRef {
  deal_id: string;
  section: string;
  clause_heading: string;
  date: string;
  source_file: string;
  deal_tier: string;
  outcome: string;
  summary: string;
  quote: string;
}

export interface PlaybookRule {
  clause_id: string;
  title: string;
  our_role: "vendor" | "customer";
  lock_state: "draft" | "approved" | "locked";
  favorable_direction: string;
  preferred_position: string;
  standard_language: string;
  acceptable_range: FallbackBand[];
  walk_away_red_lines: string[];
  surgical_exemplars: SurgicalExemplar[];
  precedents: PrecedentRef[];
  metadata?: Record<string, unknown>;
  playbook_revision?: string;
}

export interface Playbook {
  version: string;
  name: string;
  our_role: "vendor" | "customer";
  updated_at: string;
  revision?: string;
  rules: PlaybookRule[];
}

export interface TemplateSummary {
  template_id: string;
  name: string;
  agreement_type: string;
  our_role: "vendor" | "customer";
  source_path: string;
  created_at: string;
  paragraph_count: number;
  clause_count: number;
  shingle_count: number;
  enriched_rules?: number;
}

export interface PlaybookPR {
  pr_id: string;
  created_at: string;
  status: "pending" | "auto_accepted" | "approved" | "dismissed";
  rule_id: string;
  theme: string;
  change_type:
    | "add_acceptable_fallback"
    | "add_surgical_exemplar"
    | "update_preferred"
    | "add_new_rule"
    | "tighten_red_line";
  summary: string;
  proposed_patch: Record<string, unknown>;
  supporting_deals: string[];
  evidence_count: number;
  dismiss_reason: string;
  auto_accepted?: boolean;
  applied_at?: string;
  revert_meta?: Record<string, unknown>;
}

export type OnboardingTier =
  "none" | "profile_only" | "single_doc" | "recommended_deals" | "corpus";

export interface CompanyProfile {
  company_legal_name: string;
  our_role: "vendor" | "customer";
  legal_notice_email: string;
  preferred_governing_law: string;
  acceptable_venues: string[];
  exclude_un_cisg: boolean;
  liability_cap: string;
  super_cap: string;
  insurance_cgl_limit: string;
  insurance_cyber_eo_limit: string;
  payment_terms_preferred: string;
  payment_terms_fallback: string;
  billing_cadence: string;
  security_certifications: string[];
  no_llm_training_on_customer_data: boolean;
  retain_anonymized_telemetry: boolean;
  sla_uptime: string;
  support_response_standard: string;
  support_response_paid: string;
  sla_credit_cap: string;
  onboarding_completed: boolean;
  onboarding_tier: OnboardingTier;
  uploaded_docs_count: number;
  updated_at: string;
}

export interface OnboardingDocument {
  doc_id: string;
  filename: string;
  doc_kind: "template" | "deal";
  local_path: string;
  deal_name: string;
  parsed_date: string;
  clause_count: number;
  tracked_changes: number;
  comment_count: number;
  created_at: string;
}

export interface OnboardingProfileResponse {
  configured: boolean;
  profile: CompanyProfile;
  docs: OnboardingDocument[];
  playbook_rule_count: number;
}

export interface OnboardingRulePreview {
  clause_id: string;
  title: string;
  lock_state: "draft" | "approved" | "locked";
  preferred_position: string;
  standard_language: string;
  precedents_count: number;
  exemplars_count: number;
  fallbacks_count: number;
}

export interface OnboardingCompleteResponse {
  profile: CompanyProfile;
  tier: OnboardingTier;
  playbook_name: string;
  playbook_rule_count: number;
  stats: Record<string, unknown>;
  docs: OnboardingDocument[];
  preview_rules: OnboardingRulePreview[];
}

export interface OnboardingJobStatus {
  job_id: string;
  status: "running" | "completed" | "failed";
  stage: string;
  progress_pct?: number;
  started_at: string;
  completed_at?: string;
  result?: OnboardingCompleteResponse | null;
  error?: string;
}
