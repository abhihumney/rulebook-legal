const TOPIC_LABELS: Record<string, string> = {
  limitation_of_liability: "Limitation of Liability",
  indemnification: "Indemnification",
  ip_ownership: "IP Ownership",
  data_privacy_security: "Data Privacy & Security",
  payment_terms: "Payment Terms & Taxes",
  term_and_termination: "Term & Termination",
  warranties: "Warranties & Disclaimers",
  confidentiality: "Confidentiality",
  governing_law: "Governing Law & Venue",
  publicity: "Publicity & Marketing",
  assignment: "Assignment & Subcontracting",
  sla_support: "SLA & Support",
  ai_data_usage: "AI & Data Usage",
  insurance: "Insurance Coverage",
  force_majeure: "Force Majeure",
  audit_rights: "Audit Rights",
  export_controls: "Export Controls & Sanctions",
  non_solicitation: "Non-Solicitation",
  bcdr: "Business Continuity & DR",
  beta_and_precedence: "Beta & Order of Precedence",
  definitions: "Defined Terms",
  dispute_resolution: "Dispute Resolution",
  compliance_laws: "Compliance with Laws",
  notices_boilerplate: "Notices & General Boilerplate",
  scope_deliverables: "Scope & Deliverables",
  subcontracting_personnel: "Subcontracting & Personnel",
  general_template_deviation: "Template Deviation",
  general: "General Terms",
};

const CHANGE_TYPE_LABELS: Record<string, string> = {
  add_acceptable_fallback: "New Fallback Rule",
  add_surgical_exemplar: "Preferred Redline Wording",
  update_preferred: "Update Standard Position",
  add_new_rule: "New Playbook Clause",
  tighten_red_line: "Stricter Walk-Away Limit",
};

const RISK_LABELS: Record<string, string> = {
  critical: "Walk-Away Risk",
  high: "High Risk",
  medium: "Medium Risk",
  low: "Low Risk",
};

const DEAL_VAL_CURRENCY_RE =
  /(?:^|[\s_\-(\[])(?:\$|usd[\s_\-]*|acv[\s_\-]*)(\d+(?:,\d{3})*(?:\.\d+)?)\s*([km])?(?=$|[\s_\-)\].])/i;
const DEAL_VAL_SUFFIX_RE =
  /(?:^|[\s_\-(\[])(\d+(?:\.\d+)?)\s*([km])(?=$|[\s_\-)\].])/i;

export function humanizeTopic(clauseId: string): string {
  const key = clauseId.trim().toLowerCase();
  if (TOPIC_LABELS[key]) return TOPIC_LABELS[key];
  return clauseId
    .split(/[_\s]+/)
    .filter(Boolean)
    .map((w) => w.charAt(0).toUpperCase() + w.slice(1))
    .join(" ");
}

export function humanizePaperType(paperType: string): string {
  if (paperType === "our_paper") return "Edits on Our Template";
  if (paperType === "customer_paper") return "Customer's Contract";
  return paperType;
}

export function humanizeRiskLevel(level: string): string {
  return RISK_LABELS[level.toLowerCase()] || level;
}

export function humanizeChangeType(changeType: string): string {
  return CHANGE_TYPE_LABELS[changeType] || humanizeTopic(changeType);
}

export function humanizeTheme(theme: string, ruleId = ""): string {
  const key = (theme || "").trim().toLowerCase();
  if (!key || key === "other_general" || key === "general") return "";
  if (ruleId && key === `${ruleId.trim().toLowerCase()}_general`) return "";
  return humanizeTopic(key);
}

export function humanizeCondition(condition: string): string {
  const raw = (condition || "").trim();
  if (!raw || raw === "any") return "for any deal size";
  if (raw === "verified_repeated_acceptance") return "when counterparty pushes back";
  const gte = /^deal_value\s*>=\s*(\d+)/.exec(raw);
  if (gte) {
    return `for deals $${Number(gte[1]).toLocaleString()}+`;
  }
  const lt = /^deal_value\s*<\s*(\d+)/.exec(raw);
  if (lt) {
    return `for deals under $${Number(lt[1]).toLocaleString()}`;
  }
  return raw.replace(/_/g, " ");
}

export function cleanPRSummary(
  ruleId: string,
  theme: string,
  changeType: string,
  rawSummary: string,
  evidenceCount: number,
  supportingDeals: string[],
): string {
  const hasSnake = /\b[a-z]+_[a-z_]+\b/.test(rawSummary);
  const hasJargon = /surgical exemplar/i.test(rawSummary);
  if (!hasSnake && !hasJargon && rawSummary.trim()) {
    return rawSummary;
  }
  const topic = humanizeTopic(ruleId);
  const sub = humanizeTheme(theme, ruleId);
  const label = sub && sub.toLowerCase() !== topic.toLowerCase() ? `${topic} (${sub})` : topic;
  const dealCount = Math.max(1, supportingDeals.filter(Boolean).length);
  const times = evidenceCount === 1 ? "1 time" : `${evidenceCount} times`;
  const deals = dealCount === 1 ? "1 deal" : `${dealCount} deals`;
  if (changeType === "add_acceptable_fallback") {
    return `Counsel kept the counterparty's ${label} wording ${times} across ${deals}. Add this as an approved fallback.`;
  }
  if (changeType === "add_new_rule") {
    return `Counsel edited ${label} ${times} across ${deals}, which is not yet in your Playbook. Add this as a new Playbook policy.`;
  }
  return `Counsel updated ${label} ${times} across ${deals}. Save this preferred wording in your Playbook.`;
}

export function detectFilenameDealValue(filename: string): number | null {
  const stem = filename.replace(/\.(docx|pdf)$/i, "").trim();
  const m = DEAL_VAL_CURRENCY_RE.exec(stem) || DEAL_VAL_SUFFIX_RE.exec(stem);
  if (!m) return null;
  const amount = Number.parseFloat(m[1].replace(/,/g, ""));
  if (Number.isNaN(amount)) return null;
  const suffix = (m[2] || "").toLowerCase();
  const mult = suffix === "k" ? 1_000 : suffix === "m" ? 1_000_000 : 1;
  return Math.round(amount * mult * 100) / 100;
}

export function cleanDealTitle(filename: string): string {
  let stem = filename.replace(/\.(docx|pdf)$/i, "").trim();
  stem = stem.replace(/(?:_AI_v\d+|_Customer_Ready|_Lawyer_v\d+)$/i, "");
  const m = DEAL_VAL_CURRENCY_RE.exec(stem) || DEAL_VAL_SUFFIX_RE.exec(stem);
  if (m && m.index !== undefined) {
    stem = `${stem.slice(0, m.index)}${stem.slice(m.index + m[0].length)}`;
  }
  stem = stem
    .replace(/\(\s*\)|\[\s*\]/g, "")
    .replace(/[_]+/g, " ")
    .replace(/\s{2,}/g, " ")
    .replace(/^[\s\-_.]+|[\s\-_.]+$/g, "");
  return stem || "Untitled Agreement";
}

export function formatShortDate(iso: string): string {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleDateString(undefined, {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
}

export interface CommentTextSegment {
  type: "text" | "link";
  text: string;
  url?: string;
}

export interface ParsedInternalNote {
  why: string;
  pastDealsSegments: CommentTextSegment[];
  extraLines: string[];
}

function parseLinkSegments(text: string): CommentTextSegment[] {
  const re = /\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)|(https?:\/\/[^\s<>)\]]+)/g;
  const segments: CommentTextSegment[] = [];
  let pos = 0;
  let match: RegExpExecArray | null;
  while ((match = re.exec(text)) !== null) {
    if (match.index > pos) {
      segments.push({ type: "text", text: text.slice(pos, match.index) });
    }
    if (match[1] && match[2]) {
      segments.push({ type: "link", text: match[1], url: match[2] });
    } else if (match[3]) {
      const cleanUrl = match[3].replace(/[.,;:!?]+$/, "");
      segments.push({ type: "link", text: "Open signed agreement", url: cleanUrl });
    }
    pos = match.index + match[0].length;
  }
  if (pos < text.length) {
    segments.push({ type: "text", text: text.slice(pos) });
  }
  return segments;
}

export function parseInternalComment(raw: string): ParsedInternalNote {
  const lines = raw
    .split(/\r?\n/)
    .map((l) => l.trim())
    .filter(Boolean);
  let why = "";
  let pastRaw = "";
  const extraLines: string[] = [];

  for (const line of lines) {
    if (/^why\s*:/i.test(line)) {
      why = line.replace(/^why\s*:\s*/i, "").trim();
    } else if (/^past\s+deals\s*:/i.test(line)) {
      pastRaw = line.replace(/^past\s+deals\s*:\s*/i, "").trim();
    } else {
      extraLines.push(line);
    }
  }

  if (!why && !pastRaw && lines.length > 0) {
    why = lines[0];
    extraLines.shift();
  }

  return {
    why,
    pastDealsSegments: pastRaw ? parseLinkSegments(pastRaw) : [],
    extraLines,
  };
}
