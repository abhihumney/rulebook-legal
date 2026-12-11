import { afterEach, describe, expect, it, vi } from "vitest";
import {
  computeFallbackEnvelope,
  exportOpenDocumentFile,
  initWordHost,
  jumpToClauseInWord,
  normalizeAlphaNum,
  normalizeMatchText,
  selectBestParagraphIndex,
  stripInternalCommentsInWord,
} from "./wordBridge";
import { computeSurgicalDiffOps } from "./wordDiff";

afterEach(() => {
  vi.restoreAllMocks();
  delete (globalThis as { window?: unknown }).window;
});

describe("normalizeMatchText / normalizeAlphaNum", () => {
  it("straightens curly quotes and collapses whitespace", () => {
    expect(normalizeMatchText("  “Net   30”  ")).toBe('"Net 30"');
    expect(normalizeMatchText("party’s terms")).toBe("party's terms");
  });

  it("reduces text to lowercase alphanumeric words", () => {
    expect(normalizeAlphaNum("Net-30 Terms! (2026)")).toBe("net 30 terms 2026");
  });
});

describe("selectBestParagraphIndex", () => {
  const paragraphs = [
    "1. Fees are payable monthly.",
    "2. Liability is capped at fees paid.",
    "2. Liability is capped at fees paid.",
  ];

  it("finds an exact paragraph and returns -1 for empty or missing targets", () => {
    expect(selectBestParagraphIndex(paragraphs, "Liability is capped")).toBe(1);
    expect(selectBestParagraphIndex(paragraphs, "   ")).toBe(-1);
    expect(selectBestParagraphIndex(paragraphs, "No such clause anywhere.")).toBe(-1);
  });

  it("matches through punctuation differences on the alphanumeric fallback", () => {
    expect(selectBestParagraphIndex(["Payment within Net 30 terms"], "Net-30 terms!")).toBe(0);
  });

  it("prefers the duplicate nearest the hint index and one under the section heading", () => {
    expect(selectBestParagraphIndex(paragraphs, "Liability is capped", 2)).toBe(2);
    expect(selectBestParagraphIndex(paragraphs, "Liability is capped", 1)).toBe(1);
    const withHeading = [
      "Liability is capped at fees paid.",
      "9. Termination",
      "Liability is capped at fees paid.",
    ];
    expect(selectBestParagraphIndex(withHeading, "Liability is capped", 0, "9")).toBe(2);
  });
});

describe("computeFallbackEnvelope", () => {
  it("trims the envelope to the changed span with its offset", () => {
    const target = "Pay within thirty days.";
    const replacement = "Pay within 30 days.";
    const ops = computeSurgicalDiffOps(target, replacement);
    const env = computeFallbackEnvelope(target, replacement, ops);
    expect(env).not.toBeNull();
    expect(env?.trimmedOld).toBe("thirty");
    expect(env?.replText).toBe("30");
    expect(env).not.toBeNull();
    const start = env?.trimStart ?? 0;
    expect(target.slice(start, start + (env?.trimmedOld.length ?? 0))).toBe("thirty");
  });

  it("returns null when there is no changed text to trim to", () => {
    const target = "Unchanged text.";
    expect(
      computeFallbackEnvelope(target, target, computeSurgicalDiffOps(target, target)),
    ).toBeNull();
  });
});

describe("host detection outside Word", () => {
  it("reports a Server host when window is undefined", async () => {
    await expect(initWordHost()).resolves.toEqual({
      isWordHost: false,
      platform: "Server",
      supportsTrackChanges: false,
      supportsComments: false,
      documentName: "Open_Word_Document.docx",
    });
  });

  it("reports Browser Preview when window exists without Office", async () => {
    (globalThis as { window?: unknown }).window = { setTimeout };
    const info = await initWordHost();
    expect(info.isWordHost).toBe(false);
    expect(info.platform).toBe("Browser Preview");
    expect(info.documentName).toBe("Open_Word_Document.docx");
  });

  it("rejects document export and Word actions outside Microsoft Word", async () => {
    await expect(exportOpenDocumentFile()).rejects.toThrow(
      "Word document API is unavailable outside Microsoft Word.",
    );
    await expect(jumpToClauseInWord("some span")).rejects.toThrow(
      "Word.run is only available inside Microsoft Word.",
    );
    await expect(stripInternalCommentsInWord()).rejects.toThrow(
      "Word.run is only available inside Microsoft Word.",
    );
  });
});
