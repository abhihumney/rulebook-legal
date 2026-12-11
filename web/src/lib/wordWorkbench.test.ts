import { describe, expect, it } from "vitest";

import type { ReviewRecord, ReviewSummary } from "./types";
import {
  formatDurationRange,
  groupRecordsIntoWorkbenchItems,
  matchBestBaselineRunId,
  type IndexedRecord,
} from "./wordWorkbench";

function record(overrides: {
  idx: number;
  clauseId?: string;
  section?: string;
  risk?: ReviewRecord["edit"]["risk_level"];
  tableGroup?: string;
}): IndexedRecord {
  const rec: ReviewRecord = {
    revision_ids: [],
    comment_ids: [],
    edit: {
      paragraph_index: overrides.idx,
      section: overrides.section ?? "1",
      clause_id: overrides.clauseId ?? "payment_terms",
      disposition: "pushback_required",
      target_span: "Net 90",
      replacement_span: "Net 30",
      diff_ratio: 0.1,
      table_group: overrides.tableGroup,
      internal_comment: "",
      external_comment: "",
      precedent_refs: [],
      risk_level: overrides.risk ?? "medium",
      rationale: "",
    },
  };
  return { rec, idx: overrides.idx, key: `p${overrides.idx}` };
}

function summary(runId: string, sourceName: string): ReviewSummary {
  return {
    run_id: runId,
    created_at: "2026-01-01T00:00:00Z",
    source_name: sourceName,
    output_name: "Synthetic Agreement_v1.docx",
    our_role: "vendor",
    paper_type: "customer_paper",
    deal_value: null,
    matched_template: "",
    template_similarity: 0,
    triage_matched_count: 0,
    edit_count: 0,
    untouched_favorable_count: 0,
    risk_counts: { critical: 0, high: 0, medium: 0, low: 0 },
    usage: {
      provider: "mock",
      model: "mock",
      triage_model: "",
      calls: 0,
      prompt_tokens: 0,
      completion_tokens: 0,
      total_tokens: 0,
      reasoning_tokens: 0,
      estimated_cost_usd: 0,
      cost_source: "mock",
    },
    has_ai_docx: false,
    has_ready_docx: false,
  };
}

describe("groupRecordsIntoWorkbenchItems", () => {
  it("keeps ungrouped records as single cards", () => {
    const items = groupRecordsIntoWorkbenchItems([record({ idx: 0 }), record({ idx: 1 })]);
    expect(items).toEqual([
      { kind: "single", item: expect.objectContaining({ idx: 0 }) },
      { kind: "single", item: expect.objectContaining({ idx: 1 }) },
    ]);
  });

  it("groups records sharing an explicit table group and tracks highest risk", () => {
    const items = groupRecordsIntoWorkbenchItems([
      record({ idx: 0, tableGroup: "Limits Table", risk: "low" }),
      record({ idx: 1, tableGroup: "Limits Table", risk: "critical" }),
    ]);
    expect(items).toHaveLength(1);
    const first = items[0];
    expect(first.kind).toBe("table");
    if (first.kind === "table") {
      expect(first.title).toBe("Limits Table");
      expect(first.highestRisk).toBe("critical");
      expect(first.items).toHaveLength(2);
    }
  });

  it("collapses a one-item table back into a single card", () => {
    const items = groupRecordsIntoWorkbenchItems([record({ idx: 0, tableGroup: "Limits Table" })]);
    expect(items[0].kind).toBe("single");
  });
});

describe("formatDurationRange", () => {
  it("uses seconds under ninety and rounded minutes above", () => {
    expect(formatDurationRange(30, 60)).toBe("~30-60s");
    expect(formatDurationRange(60, 300)).toBe("~1-5 min");
  });
});

describe("matchBestBaselineRunId", () => {
  it("returns empty for no reviews and the first run for a generic document", () => {
    expect(matchBestBaselineRunId("Synthetic Agreement.docx", [])).toBe("");
    const reviews = [summary("run-a", "Other Agreement.docx")];
    expect(matchBestBaselineRunId("Open Word Document", reviews)).toBe("run-a");
  });

  it("prefers an exact cleaned-title match", () => {
    const reviews = [
      summary("run-a", "Other Agreement.docx"),
      summary("run-b", "Synthetic Agreement.docx"),
    ];
    expect(matchBestBaselineRunId("Synthetic Agreement.docx", reviews)).toBe("run-b");
  });
});
