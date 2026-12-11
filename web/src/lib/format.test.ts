import { describe, expect, it } from "vitest";
import {
  cleanDealTitle,
  cleanPRSummary,
  detectFilenameDealValue,
  formatShortDate,
  humanizeChangeType,
  humanizeCondition,
  humanizePaperType,
  humanizeRiskLevel,
  humanizeTheme,
  humanizeTopic,
  parseInternalComment,
} from "./format";

describe("humanizeTopic", () => {
  it("maps known clause ids to display labels", () => {
    expect(humanizeTopic("limitation_of_liability")).toBe("Limitation of Liability");
    expect(humanizeTopic("payment_terms")).toBe("Payment Terms & Taxes");
  });

  it("trims and lowercases before lookup", () => {
    expect(humanizeTopic("  CONFIDENTIALITY ")).toBe("Confidentiality");
  });

  it("title-cases unknown snake_case ids", () => {
    expect(humanizeTopic("custom_clause_type")).toBe("Custom Clause Type");
  });
});

describe("humanizePaperType / humanizeRiskLevel / humanizeChangeType", () => {
  it("labels paper types", () => {
    expect(humanizePaperType("our_paper")).toBe("Edits on Our Template");
    expect(humanizePaperType("customer_paper")).toBe("Customer's Contract");
    expect(humanizePaperType("auto")).toBe("auto");
  });

  it("labels risk levels case-insensitively and passes unknown values through", () => {
    expect(humanizeRiskLevel("CRITICAL")).toBe("Walk-Away Risk");
    expect(humanizeRiskLevel("medium")).toBe("Medium Risk");
    expect(humanizeRiskLevel("unknown")).toBe("unknown");
  });

  it("labels known change types and falls back to the topic label", () => {
    expect(humanizeChangeType("add_acceptable_fallback")).toBe("New Fallback Rule");
    expect(humanizeChangeType("tighten_red_line")).toBe("Stricter Walk-Away Limit");
    expect(humanizeChangeType("some_new_type")).toBe("Some New Type");
  });
});

describe("humanizeTheme", () => {
  it("hides empty and generic themes", () => {
    expect(humanizeTheme("")).toBe("");
    expect(humanizeTheme("general")).toBe("");
    expect(humanizeTheme("other_general")).toBe("");
    expect(humanizeTheme("payment_terms_general", "payment_terms")).toBe("");
  });

  it("humanizes a specific theme", () => {
    expect(humanizeTheme("late_payment")).toBe("Late Payment");
  });
});

describe("humanizeCondition", () => {
  it("covers the any-deal and repeated-acceptance conditions", () => {
    expect(humanizeCondition("any")).toBe("for any deal size");
    expect(humanizeCondition("")).toBe("for any deal size");
    expect(humanizeCondition("verified_repeated_acceptance")).toBe(
      "when counterparty pushes back",
    );
  });

  it("formats deal-value thresholds", () => {
    expect(humanizeCondition("deal_value >= 100000")).toContain("$100,000");
    expect(humanizeCondition("deal_value < 50000")).toContain("under $50,000");
  });

  it("passes other conditions through with underscores spaced", () => {
    expect(humanizeCondition("enterprise_only_deal")).toBe("enterprise only deal");
  });
});

describe("cleanPRSummary", () => {
  it("returns a plain summary unchanged", () => {
    const raw = "Counsel kept the standard cap wording in two recent deals.";
    expect(
      cleanPRSummary("limitation_of_liability", "general", "update_preferred", raw, 2, ["d1"]),
    ).toBe(raw);
  });

  it("rewrites jargon summaries with times and deal counts", () => {
    const out = cleanPRSummary(
      "limitation_of_liability",
      "general",
      "add_acceptable_fallback",
      "Add a surgical exemplar for this_clause",
      1,
      ["deal-a"],
    );
    expect(out).toContain("Limitation of Liability");
    expect(out).toContain("1 time");
    expect(out).toContain("1 deal");
    expect(out).toContain("approved fallback");
  });

  it("uses plural counts and the new-rule wording for add_new_rule", () => {
    const out = cleanPRSummary(
      "payment_terms",
      "late_payment",
      "add_new_rule",
      "surgical exemplar note",
      3,
      ["d1", "d2"],
    );
    expect(out).toContain("3 times");
    expect(out).toContain("2 deals");
    expect(out).toContain("not yet in your Playbook");
  });
});

describe("detectFilenameDealValue", () => {
  it("reads dollar amounts with k/m suffixes", () => {
    expect(detectFilenameDealValue("Acme_MSA_$250k.docx")).toBe(250_000);
    expect(detectFilenameDealValue("Acme ACV 1.5M.pdf")).toBe(1_500_000);
    expect(detectFilenameDealValue("Deal $1,000,000.docx")).toBe(1_000_000);
  });

  it("reads bare k/m suffixes", () => {
    expect(detectFilenameDealValue("MSA_100k.docx")).toBe(100_000);
  });

  it("returns null when no value is present", () => {
    expect(detectFilenameDealValue("Standard_MSA.docx")).toBeNull();
  });
});

describe("cleanDealTitle", () => {
  it("strips workflow suffixes, deal values, and underscores", () => {
    expect(cleanDealTitle("Acme_MSA_$250k_Lawyer_v2.docx")).toBe("Acme MSA");
    expect(cleanDealTitle("Vendor_Agreement_Customer_Ready.docx")).toBe("Vendor Agreement");
  });

  it("falls back to Untitled Agreement for an empty stem", () => {
    expect(cleanDealTitle("_.docx")).toBe("Untitled Agreement");
  });
});

describe("formatShortDate", () => {
  it("returns empty string for empty input and the input for invalid dates", () => {
    expect(formatShortDate("")).toBe("");
    expect(formatShortDate("not-a-date")).toBe("not-a-date");
  });

  it("formats a valid ISO date without throwing", () => {
    const out = formatShortDate("2026-01-15T10:30:00Z");
    expect(out.length).toBeGreaterThan(0);
    expect(out).not.toBe("2026-01-15T10:30:00Z");
  });
});

describe("parseInternalComment", () => {
  it("splits Why and Past deals lines and linkifies references", () => {
    const parsed = parseInternalComment(
      "Why: Standard is Net-30.\nPast deals: [Signed deal](https://example.com/deals/1) and https://example.com/deals/2.",
    );
    expect(parsed.why).toBe("Standard is Net-30.");
    expect(parsed.pastDealsSegments).toEqual([
      { type: "link", text: "Signed deal", url: "https://example.com/deals/1" },
      { type: "text", text: " and " },
      { type: "link", text: "Open signed agreement", url: "https://example.com/deals/2" },
    ]);
    expect(parsed.extraLines).toEqual([]);
  });

  it("keeps extra lines and treats a bare first line as the Why text", () => {
    const parsed = parseInternalComment("Because the cap was uncapped.\nExtra reviewer note.");
    expect(parsed.why).toBe("Because the cap was uncapped.");
    expect(parsed.extraLines).toEqual(["Extra reviewer note."]);
  });

  it("returns empty fields for empty input", () => {
    expect(parseInternalComment("")).toEqual({
      why: "",
      pastDealsSegments: [],
      extraLines: [],
    });
  });
});
