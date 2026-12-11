/**
 * Pure workbench grouping and baseline helpers for the Word taskpane.
 * Extracted from the taskpane page (WC-42) with no behavior change; the
 * page and its hooks import these instead of defining them inline.
 */

import { cleanDealTitle, humanizeTopic } from "./format";
import type { ReviewJobStep, ReviewRecord, ReviewSummary } from "./types";

export type RiskFilter = "all" | "critical" | "high" | "medium";
export type ReviewMode = "suggest" | "auto_redline";
export type RiskLevel = ReviewRecord["edit"]["risk_level"];

export interface LawyerDraft {
  replacement: string;
  externalComment: string;
}

export interface IndexedRecord {
  rec: ReviewRecord;
  idx: number;
  key: string;
}

export type WorkbenchItem =
  | { kind: "single"; item: IndexedRecord }
  | {
      kind: "table";
      id: string;
      title: string;
      highestRisk: RiskLevel;
      items: IndexedRecord[];
    };

export const RISK_RANK: Record<RiskLevel, number> = {
  critical: 4,
  high: 3,
  medium: 2,
  low: 1,
};

export function groupRecordsIntoWorkbenchItems(records: IndexedRecord[]): WorkbenchItem[] {
  const legacyGroupCounts: Record<string, number> = {};
  for (const entry of records) {
    const ed = entry.rec.edit;
    if (ed.table_group?.trim()) continue;
    const sec = (ed.section || "").trim();
    const isShortCellCandidate =
      Boolean(ed.target_span) &&
      ed.target_span.length <= 180 &&
      (/^(?:Exhibit|Schedule)\b/i.test(sec) ||
        (sec === "1" && (ed.clause_id === "insurance" || ed.clause_id === "sla_support")));
    if (isShortCellCandidate) {
      const legacyKey = `legacy:${sec}:${ed.clause_id}`;
      legacyGroupCounts[legacyKey] = (legacyGroupCounts[legacyKey] || 0) + 1;
    }
  }

  const out: WorkbenchItem[] = [];
  const tableMap = new Map<string, Extract<WorkbenchItem, { kind: "table" }>>();

  for (const entry of records) {
    const ed = entry.rec.edit;
    const explicitGroup = ed.table_group?.trim() || "";
    const sec = (ed.section || "").trim();
    const legacyKey = `legacy:${sec}:${ed.clause_id}`;
    const useLegacyGroup = !explicitGroup && (legacyGroupCounts[legacyKey] || 0) >= 3;

    if (!explicitGroup && !useLegacyGroup) {
      out.push({ kind: "single", item: entry });
      continue;
    }

    const groupId = explicitGroup ? `tg:${explicitGroup}` : legacyKey;
    const existing = tableMap.get(groupId);
    if (existing) {
      existing.items.push(entry);
      if (RISK_RANK[ed.risk_level] > RISK_RANK[existing.highestRisk]) {
        existing.highestRisk = ed.risk_level;
      }
    } else {
      const title = explicitGroup
        ? explicitGroup
        : `${sec ? `Section ${sec}` : humanizeTopic(ed.clause_id)} Table`;
      const created: Extract<WorkbenchItem, { kind: "table" }> = {
        kind: "table",
        id: groupId,
        title,
        highestRisk: ed.risk_level,
        items: [entry],
      };
      tableMap.set(groupId, created);
      out.push(created);
    }
  }

  // Collapse 1-item tables back into single cards so there is no pointless wrapper
  return out.map((node) =>
    node.kind === "table" && node.items.length === 1
      ? { kind: "single", item: node.items[0] }
      : node,
  );
}

export const FALLBACK_STEPS: ReviewJobStep[] = [
  {
    id: "parse",
    label: "Read agreement & map parties",
    status: "active",
    detail: "Starting review…",
  },
  { id: "route", label: "Match playbook rules & route clauses", status: "pending" },
  { id: "evaluate", label: "Analyze clauses & draft redlines", status: "pending" },
  { id: "readability", label: "Verify Accept-All readability", status: "pending" },
  { id: "consistency", label: "Cross-section & partner pre-send audit", status: "pending" },
  { id: "finalize", label: "Prepare Track Changes & clean copy", status: "pending" },
];

export function formatDurationRange(minSec: number, maxSec: number): string {
  if (maxSec < 90) {
    return `~${minSec}-${maxSec}s`;
  }
  const minMins = Math.max(1, Math.round(minSec / 60));
  const maxMins = Math.max(minMins + 1, Math.round(maxSec / 60));
  return `~${minMins}-${maxMins} min`;
}

export function matchBestBaselineRunId(docName: string, reviews: ReviewSummary[]): string {
  if (reviews.length === 0) return "";
  const normDoc = cleanDealTitle(docName).toLowerCase();
  if (!normDoc || normDoc === "open word document") {
    return reviews[0].run_id;
  }
  const docWords = new Set(normDoc.split(/\s+/).filter((w) => w.length > 2));
  let bestId = reviews[0].run_id;
  let bestScore = -1;
  for (const r of reviews) {
    const title = cleanDealTitle(r.source_name).toLowerCase();
    if (title === normDoc) return r.run_id;
    const words = title.split(/\s+/).filter((w) => w.length > 2);
    const overlap = words.filter((w) => docWords.has(w)).length;
    if (overlap > bestScore) {
      bestScore = overlap;
      bestId = r.run_id;
    }
  }
  return bestId;
}
