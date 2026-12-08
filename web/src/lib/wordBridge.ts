import type { ReviewRecord } from "./types";
import { computeSurgicalDiffOps, hasMeaningfulEqualAnchor, type DiffOp } from "./wordDiff";

/* Minimal Office.js & Word.js global declarations (avoids @types/office-js dependency bloat) */
interface OfficeFileSlice {
  data: number[] | Uint8Array | string;
}

interface OfficeAsyncResult<T> {
  status: "succeeded" | "failed" | string;
  value: T;
  error?: { message?: string };
}

interface OfficeFileHandle {
  sliceCount: number;
  getSliceAsync(index: number, cb: (res: OfficeAsyncResult<OfficeFileSlice>) => void): void;
  closeAsync(cb?: (res: OfficeAsyncResult<void>) => void): void;
}

interface WordRangeComparison {
  value: string;
}

interface WordRange {
  text: string;
  select(): void;
  delete(): void;
  expandTo(endingRange: WordRange): WordRange;
  insertText(text: string, insertLocation: string): WordRange;
  insertComment?(text: string): unknown;
  load?(props: string): void;
  compareLocationWith?(range: WordRange): WordRangeComparison;
  search(
    searchText: string,
    options?: { matchCase?: boolean; matchWholeWord?: boolean; ignorePunct?: boolean; ignoreSpace?: boolean },
  ): WordRangeCollection;
}

interface WordRangeCollection {
  items: WordRange[];
  load(props: string): void;
}

interface WordParagraph {
  text: string;
  getRange(): WordRange;
  search(
    searchText: string,
    options?: { matchCase?: boolean; matchWholeWord?: boolean; ignorePunct?: boolean; ignoreSpace?: boolean },
  ): WordRangeCollection;
  load(props: string): void;
}

interface WordParagraphCollection {
  items: WordParagraph[];
  load(props: string): void;
}

interface WordComment {
  id: string;
  content: string;
  delete(): void;
}

interface WordCommentCollection {
  items: WordComment[];
  load(props: string): void;
}

interface WordBody {
  paragraphs?: WordParagraphCollection;
  search(
    searchText: string,
    options?: { matchCase?: boolean; matchWholeWord?: boolean; ignorePunct?: boolean; ignoreSpace?: boolean },
  ): WordRangeCollection;
  getComments?(): WordCommentCollection;
}

interface WordDocument {
  body: WordBody;
  changeTrackingMode?: string;
}

interface WordRequestContext {
  document: WordDocument;
  sync(): Promise<void>;
}

declare global {
  interface Window {
    __rulebookSavedHistory?: {
      pushState: History["pushState"];
      replaceState: History["replaceState"];
    };
    Office?: {
      FileType: { Compressed: string };
      onReady: (cb?: (info: { host?: string; platform?: string }) => void) => Promise<{
        host?: string;
        platform?: string;
      }>;
      context?: {
        requirements?: {
          isSetSupported: (name: string, version?: string) => boolean;
        };
        document?: {
          url?: string;
          getFileAsync: (
            fileType: string,
            options: { sliceSize?: number },
            cb: (res: OfficeAsyncResult<OfficeFileHandle>) => void,
          ) => void;
        };
      };
    };
    Word?: {
      ChangeTrackingMode?: { trackAll: string };
      InsertLocation?: { replace: string; before: string; after: string };
      run: <T>(batch: (context: WordRequestContext) => Promise<T>) => Promise<T>;
    };
  }
}

export interface WordHostInfo {
  isWordHost: boolean;
  platform: string;
  supportsTrackChanges: boolean;
  supportsComments: boolean;
  documentName: string;
}

const INTERNAL_MARKER = "--- INTERNAL (auto-removed before sending) ---";

function extractFilenameFromUrl(rawUrl?: string): string {
  if (!rawUrl) return "Open_Word_Document.docx";
  const clean = rawUrl.split("?")[0].split("#")[0];
  const last = clean.split("/").pop() || "";
  const decoded = decodeURIComponent(last).trim();
  if (!decoded) return "Open_Word_Document.docx";
  return decoded.toLowerCase().endsWith(".docx") ? decoded : `${decoded}.docx`;
}

export async function initWordHost(timeoutMs = 2500): Promise<WordHostInfo> {
  if (typeof window === "undefined") {
    return {
      isWordHost: false,
      platform: "Server",
      supportsTrackChanges: false,
      supportsComments: false,
      documentName: "Open_Word_Document.docx",
    };
  }

  // Restore History methods if Office.js nulled them before hydration
  if (window.__rulebookSavedHistory) {
    if (!window.history.replaceState) {
      window.history.replaceState = window.__rulebookSavedHistory.replaceState;
    }
    if (!window.history.pushState) {
      window.history.pushState = window.__rulebookSavedHistory.pushState;
    }
  }

  const office = window.Office;
  if (!office?.onReady) {
    return {
      isWordHost: false,
      platform: "Browser Preview",
      supportsTrackChanges: false,
      supportsComments: false,
      documentName: "Open_Word_Document.docx",
    };
  }

  const readyInfo = await Promise.race([
    office.onReady().catch(() => ({ host: undefined, platform: undefined })),
    new Promise<{ host?: string; platform?: string }>((resolve) =>
      window.setTimeout(() => resolve({ host: undefined, platform: undefined }), timeoutMs),
    ),
  ]);

  // Re-restore History after Office.onReady() just in case
  if (window.__rulebookSavedHistory) {
    if (!window.history.replaceState) {
      window.history.replaceState = window.__rulebookSavedHistory.replaceState;
    }
    if (!window.history.pushState) {
      window.history.pushState = window.__rulebookSavedHistory.pushState;
    }
  }

  const isWord = Boolean(readyInfo?.host && String(readyInfo.host).toLowerCase().includes("word"));
  const reqs = office.context?.requirements;
  const supportsTrackChanges = Boolean(reqs?.isSetSupported?.("WordApi", "1.6"));
  const supportsComments = Boolean(reqs?.isSetSupported?.("WordApi", "1.4"));
  const docName = extractFilenameFromUrl(office.context?.document?.url);

  return {
    isWordHost: isWord,
    platform: readyInfo?.platform || (isWord ? "Word" : "Browser Preview"),
    supportsTrackChanges,
    supportsComments,
    documentName: docName,
  };
}

function normalizeSliceBytes(raw: number[] | Uint8Array | string): Uint8Array {
  if (raw instanceof Uint8Array) return raw;
  if (Array.isArray(raw)) return new Uint8Array(raw);
  const bin = atob(raw);
  const arr = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i += 1) {
    arr[i] = bin.charCodeAt(i);
  }
  return arr;
}

export async function exportOpenDocumentFile(filenameHint?: string): Promise<File> {
  const officeDoc = typeof window !== "undefined" ? window.Office?.context?.document : undefined;
  const compressedType = typeof window !== "undefined" ? window.Office?.FileType?.Compressed : "compressed";
  if (!officeDoc?.getFileAsync) {
    throw new Error("Word document API is unavailable outside Microsoft Word.");
  }

  const fileHandle = await new Promise<OfficeFileHandle>((resolve, reject) => {
    officeDoc.getFileAsync(compressedType || "compressed", { sliceSize: 65536 }, (res) => {
      if (res.status === "succeeded" && res.value) {
        resolve(res.value);
      } else {
        reject(new Error(res.error?.message || "Could not read open Word document."));
      }
    });
  });

  const chunks: Uint8Array[] = [];
  let totalBytes = 0;
  try {
    for (let i = 0; i < fileHandle.sliceCount; i += 1) {
      const slice = await new Promise<OfficeFileSlice>((resolve, reject) => {
        fileHandle.getSliceAsync(i, (res) => {
          if (res.status === "succeeded" && res.value) {
            resolve(res.value);
          } else {
            reject(new Error(res.error?.message || `Failed reading document slice ${i + 1}.`));
          }
        });
      });
      const bytes = normalizeSliceBytes(slice.data);
      chunks.push(bytes);
      totalBytes += bytes.byteLength;
    }
  } finally {
    await new Promise<void>((resolve) => {
      try {
        fileHandle.closeAsync(() => resolve());
      } catch {
        resolve();
      }
    });
  }

  const merged = new Uint8Array(totalBytes);
  let offset = 0;
  for (const chunk of chunks) {
    merged.set(chunk, offset);
    offset += chunk.byteLength;
  }

  const finalName = filenameHint || extractFilenameFromUrl(officeDoc.url);
  return new File([merged], finalName, {
    type: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
  });
}

export function normalizeMatchText(s: string): string {
  return s
    .replace(/[\u2018\u2019\u201A\u201B]/g, "'")
    .replace(/[\u201C\u201D\u201E\u201F]/g, "\"")
    .replace(/\s+/g, " ")
    .trim();
}

export function normalizeAlphaNum(s: string): string {
  return normalizeMatchText(s)
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

function paragraphStartsWithSection(text: string, section: string): boolean {
  const cleanText = text.trim();
  const cleanSec = section.trim();
  if (!cleanText || !cleanSec) return false;
  const escaped = cleanSec.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  return new RegExp(`^(?:Section\\s+)?${escaped}(?=[\\s.):\\-]|$)`, "i").test(cleanText);
}

export function selectBestParagraphIndex(
  paragraphTexts: string[],
  targetSpan: string,
  hintIndex?: number,
  section?: string,
): number {
  const normTarget = normalizeMatchText(targetSpan);
  if (!normTarget) return -1;

  const candidates: number[] = [];
  for (let i = 0; i < paragraphTexts.length; i += 1) {
    if (normalizeMatchText(paragraphTexts[i]).includes(normTarget)) {
      candidates.push(i);
    }
  }

  if (candidates.length === 0) {
    const alphaTarget = normalizeAlphaNum(targetSpan);
    if (alphaTarget) {
      for (let i = 0; i < paragraphTexts.length; i += 1) {
        if (normalizeAlphaNum(paragraphTexts[i]).includes(alphaTarget)) {
          candidates.push(i);
        }
      }
    }
  }

  if (candidates.length === 0) return -1;
  if (candidates.length === 1) return candidates[0];

  const cleanSec = (section || "").trim();
  let bestIdx = candidates[0];
  let bestScore = Number.NEGATIVE_INFINITY;

  for (const idx of candidates) {
    let score = 0;
    if (cleanSec) {
      if (paragraphStartsWithSection(paragraphTexts[idx], cleanSec)) {
        score += 10_000;
      } else {
        for (let prev = idx - 1; prev >= 0 && prev >= idx - 3; prev -= 1) {
          const pt = paragraphTexts[prev].trim();
          if (!pt) continue;
          if (paragraphStartsWithSection(pt, cleanSec)) {
            score += 6_000;
          }
          break;
        }
      }
    }
    if (typeof hintIndex === "number" && Number.isFinite(hintIndex)) {
      score -= Math.abs(idx - hintIndex);
    } else {
      score -= idx * 0.001;
    }
    if (score > bestScore) {
      bestScore = score;
      bestIdx = idx;
    }
  }
  return bestIdx;
}

export interface FallbackEnvelope {
  trimmedOld: string;
  trimStart: number;
  replText: string;
}

export function computeFallbackEnvelope(
  targetSpan: string,
  replacementSpan: string,
  ops: DiffOp[],
): FallbackEnvelope | null {
  const firstOp = ops[0];
  const lastOp = ops[ops.length - 1];
  const leadEqual = firstOp?.type === "equal" ? firstOp.text : "";
  const trailEqual = lastOp?.type === "equal" ? lastOp.text : "";
  const trimStart = leadEqual.length;
  const trimEnd = targetSpan.length - trailEqual.length;
  const rawOldSlice = targetSpan.slice(trimStart, Math.max(trimStart, trimEnd));
  const trimmedOld = rawOldSlice.trim();
  if (!trimmedOld) {
    return null;
  }
  let trimmedNew = replacementSpan;
  if (leadEqual && trimmedNew.startsWith(leadEqual)) {
    trimmedNew = trimmedNew.slice(leadEqual.length);
  }
  if (trailEqual && trimmedNew.endsWith(trailEqual)) {
    trimmedNew = trimmedNew.slice(0, trimmedNew.length - trailEqual.length);
  }
  const trimIdx = rawOldSlice.indexOf(trimmedOld);
  const leadOldWs = trimIdx > 0 ? rawOldSlice.slice(0, trimIdx) : "";
  const trailOldWs = trimIdx >= 0 ? rawOldSlice.slice(trimIdx + trimmedOld.length) : "";
  let adjNew = trimmedNew;
  if (leadOldWs && adjNew.startsWith(leadOldWs)) {
    adjNew = adjNew.slice(leadOldWs.length);
  }
  if (trailOldWs && adjNew.endsWith(trailOldWs)) {
    adjNew = adjNew.slice(0, adjNew.length - trailOldWs.length);
  }
  return {
    trimmedOld,
    trimStart: trimStart + Math.max(0, trimIdx),
    replText: adjNew,
  };
}

async function resolveParagraphScopedRange(
  context: WordRequestContext,
  targetSpan: string,
  opts?: { paragraphIndex?: number; section?: string; isTableCell?: boolean },
): Promise<WordRange | null> {
  const clean = targetSpan.trim();
  if (!clean || opts?.isTableCell || !context.document.body.paragraphs) {
    return null;
  }
  try {
    const paras = context.document.body.paragraphs;
    paras.load("items/text");
    await context.sync();
    const texts = paras.items.map((p) => p.text || "");
    const pIdx = selectBestParagraphIndex(texts, clean, opts?.paragraphIndex, opts?.section);
    if (pIdx < 0) return null;

    const paraRange = paras.items[pIdx].getRange();
    const paraText = texts[pIdx];
    let offsetInPara = paraText.indexOf(clean);
    if (offsetInPara === -1) {
      const normIdx = normalizeMatchText(paraText).indexOf(normalizeMatchText(clean));
      offsetInPara = normIdx >= 0 ? normIdx : 0;
    }
    const scoped = await searchNthInScope(
      paraRange,
      context,
      clean,
      paraText,
      offsetInPara,
      false,
    );
    if (scoped) return scoped;
    if (normalizeMatchText(paraText) === normalizeMatchText(clean)) {
      return paraRange;
    }
  } catch {
    // Fall back to document-wide search if host does not support body.paragraphs
  }
  return null;
}

async function searchBestRange(
  context: WordRequestContext,
  text: string,
  fallbackSection?: string,
): Promise<WordRange | null> {
  const clean = text.replace(/\s+/g, " ").trim();
  const candidates: string[] = [];
  if (clean) {
    if (clean.length <= 240) {
      candidates.push(clean);
    } else {
      candidates.push(clean.slice(0, 220).trim());
      candidates.push(clean.slice(0, 110).trim());
    }
    if (clean.length > 55) {
      candidates.push(clean.slice(0, 55).trim());
    }
  }
  if (fallbackSection?.trim()) {
    candidates.push(fallbackSection.trim());
  }

  for (const needle of candidates) {
    if (!needle) continue;
    for (const ignorePunct of [false, true]) {
      for (const matchCase of [true, false]) {
        const hits = context.document.body.search(needle, {
          matchCase,
          ignoreSpace: true,
          ignorePunct,
        });
        hits.load("items");
        await context.sync();
        if (hits.items.length > 0) {
          return hits.items[0];
        }
      }
    }
  }
  return null;
}

export async function jumpToClauseInWord(
  targetSpan: string,
  section?: string,
  paragraphIndex?: number,
): Promise<boolean> {
  const word = typeof window !== "undefined" ? window.Word : undefined;
  if (!word?.run) {
    throw new Error("Word.run is only available inside Microsoft Word.");
  }

  return word.run(async (context) => {
    const scoped = await resolveParagraphScopedRange(context, targetSpan, {
      paragraphIndex,
      section,
    });
    const range = scoped || (await searchBestRange(context, targetSpan, section));
    if (!range) return false;
    range.select();
    await context.sync();
    return true;
  });
}

async function resolveTargetRangeForEdit(
  context: WordRequestContext,
  targetSpan: string,
  opts?: { paragraphIndex?: number; section?: string; isTableCell?: boolean },
): Promise<WordRange | null> {
  const clean = targetSpan.trim();
  if (!clean) return null;

  const scoped = await resolveParagraphScopedRange(context, clean, opts);
  if (scoped) return scoped;

  if (clean.length <= 240) {
    return searchBestRange(context, clean);
  }

  // Word search() has a 255-char limit: anchor start + end and expandTo(),
  // picking the nearest preceding startHit before an endHit when multiple paragraphs share a prefix.
  const startPrefix = clean.slice(0, 110).trim();
  const endSuffix = clean.slice(-95).trim();
  const startHits = context.document.body.search(startPrefix, {
    matchCase: false,
    ignoreSpace: true,
    ignorePunct: true,
  });
  const endHits = context.document.body.search(endSuffix, {
    matchCase: false,
    ignoreSpace: true,
    ignorePunct: true,
  });
  startHits.load("items");
  endHits.load("items");
  await context.sync();

  if (startHits.items.length > 0 && endHits.items.length > 0) {
    if (
      startHits.items.length === 1 ||
      typeof startHits.items[0].compareLocationWith !== "function"
    ) {
      return startHits.items[0].expandTo(endHits.items[0]);
    }
    const pairChecks: Array<{ sIdx: number; eIdx: number; res: WordRangeComparison }> = [];
    for (let sIdx = 0; sIdx < startHits.items.length; sIdx += 1) {
      for (let eIdx = 0; eIdx < endHits.items.length; eIdx += 1) {
        pairChecks.push({
          sIdx,
          eIdx,
          res: startHits.items[sIdx].compareLocationWith!(endHits.items[eIdx]),
        });
      }
    }
    await context.sync();
    // Iterate start hits from latest-before-end backward so shared prefixes in earlier sections are skipped
    for (let eIdx = 0; eIdx < endHits.items.length; eIdx += 1) {
      for (let sIdx = startHits.items.length - 1; sIdx >= 0; sIdx -= 1) {
        const match = pairChecks.find((c) => c.sIdx === sIdx && c.eIdx === eIdx);
        const rel = String(match?.res?.value || "").toLowerCase();
        if (rel === "before" || rel === "adjacentbefore" || rel === "equal") {
          return startHits.items[sIdx].expandTo(endHits.items[eIdx]);
        }
      }
    }
    return startHits.items[0].expandTo(endHits.items[0]);
  }

  const startRange = startHits.items[0] || (await searchBestRange(context, startPrefix));
  if (!startRange) return null;
  if (endHits.items.length > 0) {
    return startRange.expandTo(endHits.items[0]);
  }
  return startRange;
}

function countOccurrencesBefore(
  haystack: string,
  needle: string,
  endOffset: number,
  matchCase: boolean,
  normalizeSpace = false,
): number {
  if (!needle || endOffset <= 0) return 0;
  const rawPrefix = haystack.slice(0, endOffset);
  const prefixBase = normalizeSpace ? rawPrefix.replace(/\s+/g, " ") : rawPrefix;
  const targetBase = normalizeSpace ? needle.replace(/\s+/g, " ") : needle;
  const prefix = matchCase ? prefixBase : prefixBase.toLowerCase();
  const target = matchCase ? targetBase : targetBase.toLowerCase();
  if (!target) return 0;
  let count = 0;
  let pos = 0;
  while (true) {
    const found = prefix.indexOf(target, pos);
    if (found === -1) break;
    count += 1;
    pos = found + Math.max(1, target.length);
  }
  return count;
}

async function searchNthInScope(
  scope: WordRange,
  context: WordRequestContext,
  needle: string,
  fullText: string,
  offsetInFullText: number,
  preserveEdgeSpace = false,
): Promise<WordRange | null> {
  const clean = needle.trim();
  if (!clean) return null;

  const queries = preserveEdgeSpace && needle !== clean ? [needle, clean] : [clean];
  const isShortWord = clean.length <= 3 && /^[A-Za-z0-9]+$/.test(clean);

  if (needle.length <= 240) {
    for (const query of queries) {
      const wholeWordOpts = isShortWord && query === clean ? [true, false] : [false];
      for (const matchWholeWord of wholeWordOpts) {
        for (const matchCase of [true, false]) {
          const hits = scope.search(query, {
            matchCase,
            matchWholeWord,
            ignoreSpace: false,
          });
          hits.load("items");
          await context.sync();
          if (hits.items.length > 0) {
            const occ = countOccurrencesBefore(
              fullText,
              query,
              offsetInFullText,
              matchCase,
              false,
            );
            if (occ < hits.items.length) {
              return hits.items[occ];
            }
          }
        }
      }
      // Retry with whitespace & punctuation normalization (e.g. straight vs curly apostrophes)
      const collapsed = query.replace(/\s+/g, " ");
      for (const ignorePunct of [false, true]) {
        for (const matchCase of [true, false]) {
          const hits = scope.search(collapsed, {
            matchCase,
            matchWholeWord: isShortWord && collapsed === clean,
            ignoreSpace: true,
            ignorePunct,
          });
          hits.load("items");
          await context.sync();
          if (hits.items.length > 0) {
            const occ = countOccurrencesBefore(
              fullText,
              collapsed,
              offsetInFullText,
              matchCase,
              true,
            );
            if (occ < hits.items.length) {
              return hits.items[occ];
            }
          }
        }
      }
    }
    return null;
  }

  // > 240 chars inside targetRange: anchor start + end and expandTo()
  const startAnchor = preserveEdgeSpace
    ? needle.slice(0, 110).trimEnd()
    : clean.slice(0, 110).trim();
  const endAnchor = preserveEdgeSpace
    ? needle.slice(-95).trimStart()
    : clean.slice(-95).trim();
  const startRange = await searchNthInScope(
    scope,
    context,
    startAnchor,
    fullText,
    offsetInFullText,
    preserveEdgeSpace,
  );
  if (!startRange) return null;
  const endRange = await searchNthInScope(
    scope,
    context,
    endAnchor,
    fullText,
    offsetInFullText + Math.max(0, needle.length - endAnchor.length),
    preserveEdgeSpace,
  );
  return endRange ? startRange.expandTo(endRange) : startRange;
}

type ResolvedHunkAction =
  | { kind: "replace"; range: WordRange; newText: string }
  | { kind: "delete"; range: WordRange }
  | { kind: "insert"; anchor: WordRange; location: "Before" | "After"; newText: string };

async function resolveSurgicalHunkActions(
  scope: WordRange,
  context: WordRequestContext,
  ops: DiffOp[],
  fullTargetSpan: string,
  word: NonNullable<Window["Word"]>,
): Promise<ResolvedHunkAction[] | null> {
  const actions: ResolvedHunkAction[] = [];

  for (let i = 0; i < ops.length; i += 1) {
    const op = ops[i];
    if (op.type === "equal") continue;

    if (op.type === "replace") {
      // Preserve any edge whitespace if Word range trimming strips leading/trailing spaces
      const trimmedOld = op.oldText.trim();
      if (!trimmedOld) return null;
      const leadDiff = op.oldText.slice(0, op.oldText.indexOf(trimmedOld));
      const trailDiff = op.oldText.slice(op.oldText.indexOf(trimmedOld) + trimmedOld.length);
      let adjNew = op.newText;
      if (leadDiff && adjNew.startsWith(leadDiff)) {
        adjNew = adjNew.slice(leadDiff.length);
      }
      if (trailDiff && adjNew.endsWith(trailDiff)) {
        adjNew = adjNew.slice(0, adjNew.length - trailDiff.length);
      }
      const subRange = await searchNthInScope(
        scope,
        context,
        trimmedOld,
        fullTargetSpan,
        op.oldStart + leadDiff.length,
      );
      if (!subRange) return null;
      actions.push({ kind: "replace", range: subRange, newText: adjNew });
    } else if (op.type === "delete") {
      // If pure whitespace delete, let fallback envelope handle cleanly
      if (!op.oldText.trim()) return null;
      const subRange = await searchNthInScope(
        scope,
        context,
        op.oldText,
        fullTargetSpan,
        op.oldStart,
        true,
      );
      if (!subRange) return null;
      actions.push({ kind: "delete", range: subRange });
    } else if (op.type === "insert") {
      // Anchor on adjacent equal text: prefer "Before" next equal when inserting a trailing-space prefix (e.g. "No ")
      const prevEqual = i > 0 && ops[i - 1].type === "equal" ? ops[i - 1] : null;
      const nextEqual = i + 1 < ops.length && ops[i + 1].type === "equal" ? ops[i + 1] : null;
      const anchorBeforeNext = async (next: Extract<DiffOp, { type: "equal" }>) => {
        const anchorSlice = next.text.trimStart().slice(0, 60).trim();
        const leadWs = next.text.slice(0, next.text.length - next.text.trimStart().length);
        const anchorRange = await searchNthInScope(
          scope,
          context,
          anchorSlice,
          fullTargetSpan,
          next.oldStart + leadWs.length,
        );
        if (!anchorRange) return false;
        actions.push({
          kind: "insert",
          anchor: anchorRange,
          location: (word.InsertLocation?.before as "Before") || "Before",
          newText: op.newText,
        });
        return true;
      };
      const anchorAfterPrev = async (prev: Extract<DiffOp, { type: "equal" }>) => {
        const anchorSlice = prev.text.trimEnd().slice(-60).trim();
        const anchorOff = prev.oldEnd - prev.text.slice(prev.text.trimEnd().length).length - anchorSlice.length;
        const anchorRange = await searchNthInScope(
          scope,
          context,
          anchorSlice,
          fullTargetSpan,
          Math.max(prev.oldStart, anchorOff),
        );
        if (!anchorRange) return false;
        const trailingWs = prev.text.slice(prev.text.trimEnd().length);
        const insText = trailingWs && !/^\s/.test(op.newText)
          ? `${trailingWs}${op.newText}`
          : op.newText;
        actions.push({
          kind: "insert",
          anchor: anchorRange,
          location: (word.InsertLocation?.after as "After") || "After",
          newText: insText,
        });
        return true;
      };

      const prefersNextBefore =
        /\s$/.test(op.newText) && nextEqual && nextEqual.type === "equal" && nextEqual.text.trim();
      if (prefersNextBefore && nextEqual.type === "equal") {
        if (!(await anchorBeforeNext(nextEqual))) return null;
      } else if (prevEqual && prevEqual.type === "equal" && prevEqual.text.trim()) {
        if (!(await anchorAfterPrev(prevEqual))) return null;
      } else if (nextEqual && nextEqual.type === "equal" && nextEqual.text.trim()) {
        if (!(await anchorBeforeNext(nextEqual))) return null;
      } else {
        return null;
      }
    }
  }

  // Disjointness & monotonic ordering guard: abort surgical mode cleanly if any resolved hunk overlaps or flips order
  if (actions.length >= 2) {
    const orderedRanges = actions.map((a) => (a.kind === "insert" ? a.anchor : a.range));
    if (typeof orderedRanges[0]?.compareLocationWith === "function") {
      try {
        const cmps: Array<{ leftKind: string; rightKind: string; res: WordRangeComparison }> = [];
        for (let k = 0; k < orderedRanges.length - 1; k += 1) {
          cmps.push({
            leftKind: actions[k].kind,
            rightKind: actions[k + 1].kind,
            res: orderedRanges[k].compareLocationWith!(orderedRanges[k + 1]),
          });
        }
        await context.sync();
        for (const { leftKind, rightKind, res } of cmps) {
          const val = String(res?.value || "").toLowerCase();
          const allowed =
            val === "before" ||
            val === "adjacentbefore" ||
            (val === "equal" && leftKind === "insert" && rightKind === "insert");
          if (!allowed) {
            return null;
          }
        }
      } catch {
        // Hosts without compareLocationWith proceed with resolved ranges.
      }
    }
  }

  return actions;
}

export async function applyEditInWord(
  edit: ReviewRecord["edit"],
  opts: { includeInternalNote?: boolean } = {},
): Promise<{ applied: boolean; commented: boolean; reason?: string }> {
  const word = typeof window !== "undefined" ? window.Word : undefined;
  if (!word?.run) {
    throw new Error("Word.run is only available inside Microsoft Word.");
  }

  return word.run(async (context) => {
    if (word.ChangeTrackingMode?.trackAll && "changeTrackingMode" in context.document) {
      try {
        context.document.changeTrackingMode = word.ChangeTrackingMode.trackAll;
      } catch {
        // Older Word hosts ignore changeTrackingMode; insertion still proceeds cleanly.
      }
    }

    const range = await resolveTargetRangeForEdit(context, edit.target_span, {
      paragraphIndex: edit.paragraph_index,
      section: edit.section,
      isTableCell: edit.is_table_cell,
    });
    if (!range) {
      return {
        applied: false,
        commented: false,
        reason: "Could not locate exact target span in the open Word document.",
      };
    }

    const ops = computeSurgicalDiffOps(edit.target_span, edit.replacement_span);
    const changedOps = ops.filter((op) => op.type !== "equal");
    if (changedOps.length === 0) {
      return { applied: true, commented: false };
    }

    const replaceMode = word.InsertLocation?.replace || "Replace";
    let anchorForComment: WordRange = range;

    // Prefer surgical word-level Track Changes whenever meaningful unchanged words anchor the edit
    let appliedSurgically = false;
    if (hasMeaningfulEqualAnchor(ops)) {
      const actions = await resolveSurgicalHunkActions(
        range,
        context,
        ops,
        edit.target_span,
        word,
      );
      if (actions && actions.length > 0) {
        // Apply right-to-left so earlier resolved ranges remain exact; keep earliest non-delete range for comments
        let firstNonDeleteRange: WordRange | null = null;
        for (let i = actions.length - 1; i >= 0; i -= 1) {
          const act = actions[i];
          if (act.kind === "replace") {
            firstNonDeleteRange = act.range.insertText(act.newText, replaceMode);
          } else if (act.kind === "delete") {
            act.range.delete();
          } else {
            firstNonDeleteRange = act.anchor.insertText(act.newText, act.location);
          }
        }
        anchorForComment = firstNonDeleteRange || range;
        appliedSurgically = true;
      }
    }

    if (!appliedSurgically) {
      // Minimal trimmed envelope fallback preserving boundary whitespace across punctuation-to-space boundaries
      const env = computeFallbackEnvelope(edit.target_span, edit.replacement_span, ops);
      const trimmedRange = env
        ? await searchNthInScope(range, context, env.trimmedOld, edit.target_span, env.trimStart)
        : null;
      const targetToReplace = trimmedRange || range;
      const replText = trimmedRange && env ? env.replText : edit.replacement_span;
      anchorForComment = targetToReplace.insertText(replText, replaceMode);
    }

    anchorForComment.select();

    let commented = false;
    const extComment = edit.external_comment.trim();
    const intComment = edit.internal_comment.trim();
    const parts: string[] = [];
    if (extComment) parts.push(extComment);
    if (opts.includeInternalNote && intComment) {
      parts.push(`${INTERNAL_MARKER}\n${intComment}`);
    }
    const finalComment = parts.join("\n\n");

    if (finalComment && typeof anchorForComment.insertComment === "function") {
      try {
        anchorForComment.insertComment(finalComment);
        commented = true;
      } catch {
        commented = false;
      }
    }

    await context.sync();
    return { applied: true, commented };
  });
}

export async function stripInternalCommentsInWord(): Promise<{
  deleted: number;
  cleaned: number;
  remaining: number;
}> {
  const word = typeof window !== "undefined" ? window.Word : undefined;
  if (!word?.run) {
    throw new Error("Word.run is only available inside Microsoft Word.");
  }

  return word.run(async (context) => {
    if (typeof context.document.body.getComments !== "function") {
      throw new Error("This Word host does not support WordApi 1.4 comment cleanup.");
    }
    const comments = context.document.body.getComments();
    comments.load("items");
    await context.sync();

    for (const c of comments.items) {
      (c as unknown as { load: (p: string) => void }).load?.("id,content");
    }
    await context.sync();

    let deleted = 0;
    let cleaned = 0;
    let remaining = 0;
    for (const c of comments.items) {
      const txt = (c.content || "").trim();
      const idx = txt.indexOf(INTERNAL_MARKER);
      try {
        if (idx !== -1) {
          const externalPart = txt.slice(0, idx).trim();
          if (!externalPart) {
            c.delete();
            deleted += 1;
          } else {
            c.content = externalPart;
            cleaned += 1;
            remaining += 1;
          }
        } else if (/^\[internal\]/i.test(txt) || /^why\s*:/i.test(txt)) {
          c.delete();
          deleted += 1;
        } else if (txt) {
          remaining += 1;
        }
      } catch {
        remaining += 1;
      }
    }
    await context.sync();
    return { deleted, cleaned, remaining };
  });
}
