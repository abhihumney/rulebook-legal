import { describe, expect, it } from "vitest";
import {
  changeRatio,
  computeSurgicalDiffOps,
  hasMeaningfulEqualAnchor,
  tokenizeWords,
  type DiffOp,
} from "./wordDiff";

function reconstructAccepted(ops: DiffOp[]): string {
  return ops
    .map((op) => {
      if (op.type === "equal") return op.text;
      if (op.type === "delete") return "";
      return op.newText;
    })
    .join("");
}

function reconstructRejected(ops: DiffOp[]): string {
  return ops
    .map((op) => {
      if (op.type === "equal") return op.text;
      if (op.type === "insert") return "";
      return op.oldText;
    })
    .join("");
}

describe("tokenizeWords", () => {
  it("returns no tokens for empty text", () => {
    expect(tokenizeWords("")).toEqual([]);
  });

  it("keeps words and whitespace as separate tokens and splits trailing punctuation", () => {
    expect(tokenizeWords("Pay in 30 days.")).toEqual([
      "Pay",
      " ",
      "in",
      " ",
      "30",
      " ",
      "days",
      ".",
    ]);
  });

  it("round-trips tokenization back to the original text", () => {
    const text = "Liability is capped at fees paid; termination requires 30 days' notice!";
    expect(tokenizeWords(text).join("")).toBe(text);
  });
});

describe("computeSurgicalDiffOps", () => {
  it("returns a single equal op for identical text and no ops for two empty strings", () => {
    expect(computeSurgicalDiffOps("Same text.", "Same text.")).toEqual([
      { type: "equal", text: "Same text.", oldStart: 0, oldEnd: 10 },
    ]);
    expect(computeSurgicalDiffOps("", "")).toEqual([]);
  });

  it("returns a pure insert for empty before text and a pure delete for empty after text", () => {
    expect(computeSurgicalDiffOps("", "New clause.")).toEqual([
      { type: "insert", newText: "New clause.", oldStart: 0, oldEnd: 0 },
    ]);
    expect(computeSurgicalDiffOps("Old clause.", "")).toEqual([
      { type: "delete", oldText: "Old clause.", oldStart: 0, oldEnd: 11 },
    ]);
  });

  it.each([
    ["word replacement", "Pay within thirty days.", "Pay within 30 days."],
    [
      "inserted words",
      "Either party may terminate.",
      "Either party may terminate for convenience.",
    ],
    ["deleted words", "Either party may terminate for convenience.", "Either party may terminate."],
    ["punctuation change", "Documentation shall be provided.", "Documentation, shall be provided."],
    ["complete rewrite", "Fees are due monthly.", "Fees are payable annually in advance."],
    ["number swap with connector", "Term is fifteen (15) days.", "Term is thirty (30) days."],
  ])("reconstructs both sides exactly for %s", (_label, before, after) => {
    const ops = computeSurgicalDiffOps(before, after);
    expect(reconstructAccepted(ops)).toBe(after);
    expect(reconstructRejected(ops)).toBe(before);
    // Old offsets must tile the original text contiguously.
    let cursor = 0;
    for (const op of ops) {
      expect(op.oldStart).toBe(cursor);
      cursor = op.oldEnd;
    }
    expect(cursor).toBe(before.length);
  });
});

describe("hasMeaningfulEqualAnchor", () => {
  it("is true when one equal run holds at least two words", () => {
    const ops = computeSurgicalDiffOps("Pay within thirty days.", "Pay within 30 days.");
    expect(hasMeaningfulEqualAnchor(ops)).toBe(true);
  });

  it("is true when scattered equal runs add up to three words", () => {
    const ops = computeSurgicalDiffOps("a b c", "x b y");
    // Only "b" is equal, so this is false; build a true case explicitly below.
    expect(hasMeaningfulEqualAnchor(ops)).toBe(false);
    const anchored: DiffOp[] = [
      { type: "equal", text: "one ", oldStart: 0, oldEnd: 4 },
      { type: "replace", oldText: "old", newText: "new", oldStart: 4, oldEnd: 7 },
      { type: "equal", text: " two words", oldStart: 7, oldEnd: 17 },
    ];
    expect(hasMeaningfulEqualAnchor(anchored)).toBe(true);
  });

  it("is false for a full replacement with no equal text", () => {
    const ops = computeSurgicalDiffOps("Fees are due monthly.", "Fees are payable annually.");
    const equalWords = ops
      .filter((op) => op.type === "equal")
      .map((op) => (op.type === "equal" ? op.text : ""))
      .join(" ");
    // The shared prefix "Fees are" is a real anchor, so expect true here and
    // use a disjoint pair for the false case.
    expect(equalWords).toContain("Fees");
    expect(hasMeaningfulEqualAnchor(ops)).toBe(true);
    expect(hasMeaningfulEqualAnchor(computeSurgicalDiffOps("alpha beta", "gamma delta"))).toBe(
      false,
    );
  });
});

describe("changeRatio", () => {
  it("is 0 when nothing changed", () => {
    const before = "Pay within thirty days.";
    expect(changeRatio(computeSurgicalDiffOps(before, before), before)).toBe(0);
  });

  it("is 1 for empty before text", () => {
    expect(changeRatio(computeSurgicalDiffOps("", "New."), "")).toBe(1);
  });

  it("counts changed words against the before word count", () => {
    const before = "one two three four";
    const ops = computeSurgicalDiffOps(before, "one two changed four");
    expect(changeRatio(ops, before)).toBeCloseTo(0.25);
  });
});
