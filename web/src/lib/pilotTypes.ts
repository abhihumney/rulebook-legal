export type PaperType = "customer_paper" | "our_paper";
export type EditGrade = "accept_as_is" | "accept_modified" | "reject";
export type FlagTriage = "confirmed" | "false_alarm" | "unresolved";
export type PilotVerdict = "PASS" | "NEEDS_WORK" | "NOT_YET_READY";

export interface PilotThresholds {
  min_acceptance_rate: number;
  max_missed_critical_traps: number;
  max_unresolved_invariant_violations: number;
}

export interface ManualFlagCounts {
  confirmed: number;
  false_alarm: number;
  unresolved: number;
}

export interface PilotDeal {
  id: string;
  deal_code: string;
  run_id: string | null;
  manual_mode: boolean;
  paper_type: PaperType;
  word_count: number;
  pass_a_completed: boolean;
  edit_grades: Record<string, EditGrade>;
  manual_edit_count: number;
  manual_accept_as_is: number;
  manual_accept_modified: number;
  manual_reject: number;
  missed_critical: number;
  missed_non_critical: number;
  flag_triage: Record<string, FlagTriage>;
  manual_flag_counts: Record<string, ManualFlagCounts>;
  readability_checked: number;
  readability_unreadable: number;
  minutes_saved_reported: number;
  model_cost_usd_override: number | null;
}

export interface PilotWorkspace {
  pilot_code: string;
  locked: boolean;
  locked_on: string | null;
  provider: string;
  model: string;
  playbook_version: string;
  playbook_revision: string;
  thresholds: PilotThresholds;
  word_check_done: boolean;
  deals: PilotDeal[];
}

export interface PilotFlagItem {
  key: string;
  kind: string;
  source: "remaining_flag" | "withheld_edit";
  title: string;
  description: string;
  paragraph_indices: number[];
  detail: string;
  section?: string;
  in_v1_scorecard: boolean;
}

export interface PilotReviewOption {
  run_id: string;
  created_at: string;
  source_name: string;
  paper_type: PaperType;
  word_count: number | null;
  edit_count: number;
  provider: string;
  model: string;
  playbook_version: string;
  review_status: "completed" | "incomplete";
  failed_batch_count: number;
  estimated_cost_usd: number;
  cost_source: string;
  flag_count: number;
  flags: PilotFlagItem[];
  deferred_budget_count: number;
  has_ai_docx: boolean;
  has_ready_docx: boolean;
  is_mock: boolean;
}

export interface PilotStateResponse {
  workspace: PilotWorkspace;
  revision: string;
  updated_at: string;
  playbook_changed: boolean;
  defaults: {
    provider: string;
    model: string;
    playbook_version: string;
    playbook_revision: string;
    rule_count: number;
    today: string;
  };
  reviews: PilotReviewOption[];
  flag_labels: Record<string, { title: string; description: string }>;
}

export interface PilotExportDealRow {
  deal_code: string;
  paper_type: PaperType;
  word_count: number;
  edit_count: number;
  accept_as_is: number;
  accept_modified: number;
  reject: number;
  accepted_rate: number;
  missed_critical: number;
  missed_non_critical: number;
  flags_unresolved: number;
  minutes_saved_reported: number;
  model_cost_usd: number;
}

export interface PilotAdditionalFlagNote {
  kind: string;
  label: string;
  raised: number;
  confirmed: number;
  false_alarm: number;
  unresolved: number;
}

export interface PilotExportResponse {
  valid: boolean;
  v1_scorecard_valid: boolean;
  verdict: PilotVerdict;
  verdict_label: string;
  errors: string[];
  readiness_issues: string[];
  warnings: string[];
  scorecard: Record<string, unknown>;
  totals: {
    deals: number;
    word_count: number;
    edit_count: number;
    accept_as_is: number;
    accept_modified: number;
    reject: number;
    accepted_count: number;
    acceptance_rate: number;
    missed_critical: number;
    missed_non_critical: number;
    unresolved_all_flags: number;
    all_flags_raised: number;
    all_flags_false_alarm: number;
    readability_checked: number;
    readability_unreadable: number;
    minutes_saved_reported: number;
    model_cost_usd: number;
    deferred_budget_edits: number;
    v1_flags: { raised: number; confirmed: number; false_alarm: number; unresolved: number };
    extended_flags: { raised: number; confirmed: number; false_alarm: number; unresolved: number };
    verdicts: {
      acceptance_rate: boolean;
      missed_critical_traps: boolean;
      unresolved_invariant_violations: boolean;
    };
    deal_rows: PilotExportDealRow[];
  };
  extended_flags: Record<
    string,
    { raised: number; confirmed: number; false_alarm: number; unresolved: number }
  >;
  additional_flag_notes: PilotAdditionalFlagNote[];
  markdown: string;
  executive_summary: string;
}
