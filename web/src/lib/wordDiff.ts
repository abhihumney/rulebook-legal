/**
 * Pure word-level surgical diff engine for Microsoft Word Track Changes & taskpane cards.
 * Mirrors Rulebook's Python TOKEN_RE (`\S+|\s+`) so edits change only minimal words
 * while guaranteeing exact Accept-All reconstruction.
 */

export type DiffOp =
  | { type: "equal"; text: string; oldStart: number; oldEnd: number }
  | { type: "replace"; oldText: string; newText: string; oldStart: number; oldEnd: number }
  | { type: "delete"; oldText: string; oldStart: number; oldEnd: number }
  | { type: "insert"; newText: string; oldStart: number; oldEnd: number };

type RawOp =
  | { type: "equal"; oldTokens: string[]; newTokens: string[] }
  | { type: "delete"; oldTokens: string[]; newTokens: string[] }
  | { type: "insert"; oldTokens: string[]; newTokens: string[] }
  | { type: "replace"; oldTokens: string[]; newTokens: string[] };

export function tokenizeWords(text: string): string[] {
  if (!text) return [];
  const raw = text.match(/\S+|\s+/g) ?? [];
  const tokens: string[] = [];
  for (const tok of raw) {
    // Split trailing sentence punctuation from words ("convenience." -> "convenience", ".")
    // while keeping abbreviations/section numbers ("3.2", "U.S.", "(15)") intact.
    const m = tok.match(/^(.+?)([.,;:!?]+)$/);
    if (m && m[1].length >= 2 && !m[1].endsWith(".") && !/^\s+$/.test(tok)) {
      tokens.push(m[1], m[2]);
    } else {
      tokens.push(tok);
    }
  }
  return tokens;
}

function lcsMiddleOps(a: string[], b: string[]): RawOp[] {
  const m = a.length;
  const n = b.length;
  if (m === 0 && n === 0) return [];
  if (m === 0) return [{ type: "insert", oldTokens: [], newTokens: b }];
  if (n === 0) return [{ type: "delete", oldTokens: a, newTokens: [] }];

  // Guardrail for unusually huge spans so UI stays instant
  if (m * n > 250_000) {
    return [{ type: "replace", oldTokens: a, newTokens: b }];
  }

  // Flat Int32Array DP table for LCS lengths
  const cols = n + 1;
  const dp = new Int32Array((m + 1) * cols);
  for (let i = m - 1; i >= 0; i -= 1) {
    const rowOff = i * cols;
    const nextRowOff = (i + 1) * cols;
    for (let j = n - 1; j >= 0; j -= 1) {
      if (a[i] === b[j]) {
        dp[rowOff + j] = 1 + dp[nextRowOff + j + 1];
      } else {
        const down = dp[nextRowOff + j];
        const right = dp[rowOff + j + 1];
        dp[rowOff + j] = down >= right ? down : right;
      }
    }
  }

  const raw: RawOp[] = [];
  let i = 0;
  let j = 0;
  while (i < m && j < n) {
    if (a[i] === b[j]) {
      if (raw.length && raw[raw.length - 1].type === "equal") {
        raw[raw.length - 1].oldTokens.push(a[i]);
        raw[raw.length - 1].newTokens.push(b[j]);
      } else {
        raw.push({ type: "equal", oldTokens: [a[i]], newTokens: [b[j]] });
      }
      i += 1;
      j += 1;
    } else if (dp[(i + 1) * cols + j] >= dp[i * cols + j + 1]) {
      if (raw.length && raw[raw.length - 1].type === "delete") {
        raw[raw.length - 1].oldTokens.push(a[i]);
      } else {
        raw.push({ type: "delete", oldTokens: [a[i]], newTokens: [] });
      }
      i += 1;
    } else {
      if (raw.length && raw[raw.length - 1].type === "insert") {
        raw[raw.length - 1].newTokens.push(b[j]);
      } else {
        raw.push({ type: "insert", oldTokens: [], newTokens: [b[j]] });
      }
      j += 1;
    }
  }
  while (i < m) {
    if (raw.length && raw[raw.length - 1].type === "delete") {
      raw[raw.length - 1].oldTokens.push(a[i]);
    } else {
      raw.push({ type: "delete", oldTokens: [a[i]], newTokens: [] });
    }
    i += 1;
  }
  while (j < n) {
    if (raw.length && raw[raw.length - 1].type === "insert") {
      raw[raw.length - 1].newTokens.push(b[j]);
    } else {
      raw.push({ type: "insert", oldTokens: [], newTokens: [b[j]] });
    }
    j += 1;
  }

  return raw;
}

function coalesceRawOps(ops: RawOp[]): RawOp[] {
  // 1. Merge adjacent delete + insert (or insert + delete) into replace
  const pass1: RawOp[] = [];
  for (const op of ops) {
    const prev = pass1[pass1.length - 1];
    if (prev && prev.type !== "equal" && op.type !== "equal") {
      prev.type = "replace";
      prev.oldTokens.push(...op.oldTokens);
      prev.newTokens.push(...op.newTokens);
    } else {
      pass1.push({
        type: op.type,
        oldTokens: [...op.oldTokens],
        newTokens: [...op.newTokens],
      });
    }
  }

  // 2. Merge two non-equal hunks separated ONLY by whitespace or a tiny <= 3 char connector
  // (e.g., "fifteen" + " " + "(15)" -> single clean swap "fifteen (15)" -> "thirty (30)").
  const pass2: RawOp[] = [];
  let idx = 0;
  while (idx < pass1.length) {
    const cur = pass1[idx];
    const next = pass1[idx + 1];
    const afterNext = pass1[idx + 2];
    if (
      cur.type !== "equal" &&
      next &&
      next.type === "equal" &&
      afterNext &&
      afterNext.type !== "equal"
    ) {
      const bridgeText = next.oldTokens.join("");
      const nonWsChars = bridgeText.replace(/\s+/g, "");
      if (nonWsChars.length <= 3) {
        const merged: RawOp = {
          type: "replace",
          oldTokens: [...cur.oldTokens, ...next.oldTokens, ...afterNext.oldTokens],
          newTokens: [...cur.newTokens, ...next.newTokens, ...afterNext.newTokens],
        };
        // Replace cur in pass1 in-place so cascading tiny connectors also merge cleanly
        pass1.splice(idx, 3, merged);
        continue;
      }
    }
    pass2.push(cur);
    idx += 1;
  }

  return pass2;
}

function trimReplaceWhitespace(rawOps: RawOp[]): RawOp[] {
  const out: RawOp[] = [];

  const pushEqual = (tokens: string[]) => {
    if (!tokens.length) return;
    const prev = out[out.length - 1];
    if (prev && prev.type === "equal") {
      prev.oldTokens.push(...tokens);
      prev.newTokens.push(...tokens);
    } else {
      out.push({ type: "equal", oldTokens: [...tokens], newTokens: [...tokens] });
    }
  };

  for (const op of rawOps) {
    if (op.type === "equal") {
      pushEqual(op.oldTokens);
      continue;
    }

    const oldT = [...op.oldTokens];
    const newT = [...op.newTokens];

    // Trim leading identical whitespace tokens
    const leadWs: string[] = [];
    while (oldT.length && newT.length && oldT[0] === newT[0] && /^\s+$/.test(oldT[0])) {
      leadWs.push(oldT.shift() as string);
      newT.shift();
    }

    // Trim trailing identical whitespace tokens
    const trailWs: string[] = [];
    while (
      oldT.length &&
      newT.length &&
      oldT[oldT.length - 1] === newT[newT.length - 1] &&
      /^\s+$/.test(oldT[oldT.length - 1])
    ) {
      trailWs.unshift(oldT.pop() as string);
      newT.pop();
    }

    pushEqual(leadWs);

    if (oldT.length && newT.length) {
      out.push({ type: "replace", oldTokens: oldT, newTokens: newT });
    } else if (oldT.length) {
      out.push({ type: "delete", oldTokens: oldT, newTokens: [] });
    } else if (newT.length) {
      out.push({ type: "insert", oldTokens: [], newTokens: newT });
    }

    pushEqual(trailWs);
  }

  return out;
}

function absorbWordBoundaryPunctuation(rawOps: RawOp[]): RawOp[] {
  const ops: RawOp[] = rawOps.map((op) => ({
    type: op.type,
    oldTokens: [...op.oldTokens],
    newTokens: [...op.newTokens],
  }));

  for (let i = 0; i < ops.length; i += 1) {
    const op = ops[i];
    if (op.type === "equal") continue;

    // 1. If a replace/delete starts with whitespace in oldTokens (and newTokens does NOT start
    // with whitespace), absorb the preceding equal word so Word Track Changes never leaves
    // an orphaned space before punctuation (e.g. "Documentation ," or "Pricing .").
    const oldStartsWs = op.oldTokens.length > 0 && /^\s+$/.test(op.oldTokens[0]);
    const oldStartsPunct = op.oldTokens.length > 0 && /^[,;:.!?)]/.test(op.oldTokens[0]);
    const newStartsWs = op.newTokens.length > 0 && /^\s+$/.test(op.newTokens[0]);
    const newStartsPunct = op.newTokens.length > 0 && /^[,;:.!?)]/.test(op.newTokens[0]);
    const nextOp = i + 1 < ops.length ? ops[i + 1] : null;
    const nextStartsPunct = Boolean(
      nextOp &&
      nextOp.type === "equal" &&
      nextOp.oldTokens.length > 0 &&
      /^[,;:.!?)]/.test(nextOp.oldTokens[0]),
    );
    const shouldAbsorbLeft =
      (oldStartsWs && !newStartsWs && (op.type === "replace" || !nextOp || nextStartsPunct)) ||
      (newStartsPunct && i > 0 && ops[i - 1].type === "equal") ||
      (op.type === "replace" &&
        oldStartsPunct &&
        newStartsWs &&
        i > 0 &&
        ops[i - 1].type === "equal");

    if (shouldAbsorbLeft && i > 0 && ops[i - 1].type === "equal") {
      const prev = ops[i - 1];
      const pulled: string[] = [];
      while (prev.oldTokens.length && /^\s+$/.test(prev.oldTokens[prev.oldTokens.length - 1])) {
        pulled.unshift(prev.oldTokens.pop() as string);
        prev.newTokens.pop();
      }
      if (prev.oldTokens.length && !/^\s+$/.test(prev.oldTokens[prev.oldTokens.length - 1])) {
        const anchorWord = prev.oldTokens.pop() as string;
        prev.newTokens.pop();
        op.oldTokens = [anchorWord, ...pulled, ...op.oldTokens];
        // If prev had trailing whitespace before a punctuation-starting op, drop that orphaned space in newTokens.
        const newLead = newStartsPunct && pulled.length ? [anchorWord] : [anchorWord, ...pulled];
        op.newTokens = [...newLead, ...op.newTokens];
        if (op.oldTokens.length && op.newTokens.length) {
          op.type = "replace";
        }
      } else if (pulled.length) {
        // Restore whitespace if no anchor word preceded it
        prev.oldTokens.push(...pulled);
        prev.newTokens.push(...pulled);
      }
    }

    // 2. If a replace/delete ends with whitespace in oldTokens while newTokens does not end
    // with whitespace, absorb the next equal non-whitespace word so trailing spaces aren't orphaned.
    const oldEndsWs =
      op.oldTokens.length > 0 && /^\s+$/.test(op.oldTokens[op.oldTokens.length - 1]);
    const newEndsWs =
      op.newTokens.length > 0 && /^\s+$/.test(op.newTokens[op.newTokens.length - 1]);
    if (
      oldEndsWs &&
      !newEndsWs &&
      op.type === "replace" &&
      i + 1 < ops.length &&
      ops[i + 1].type === "equal"
    ) {
      const nxt = ops[i + 1];
      const pulled: string[] = [];
      while (nxt.oldTokens.length && /^\s+$/.test(nxt.oldTokens[0])) {
        pulled.push(nxt.oldTokens.shift() as string);
        nxt.newTokens.shift();
      }
      if (nxt.oldTokens.length && !/^\s+$/.test(nxt.oldTokens[0])) {
        const anchorWord = nxt.oldTokens.shift() as string;
        nxt.newTokens.shift();
        op.oldTokens = [...op.oldTokens, ...pulled, anchorWord];
        op.newTokens = [...op.newTokens, ...pulled, anchorWord];
      } else if (pulled.length) {
        nxt.oldTokens.unshift(...pulled);
        nxt.newTokens.unshift(...pulled);
      }
    }
  }

  return ops.filter((op) => op.oldTokens.length > 0 || op.newTokens.length > 0);
}

function anchorAmbiguousShortOps(rawOps: RawOp[]): RawOp[] {
  const ops: RawOp[] = rawOps.map((op) => ({
    type: op.type,
    oldTokens: [...op.oldTokens],
    newTokens: [...op.newTokens],
  }));

  for (let i = 0; i < ops.length; i += 1) {
    const op = ops[i];
    if (op.type !== "delete" && op.type !== "replace") continue;
    const trimmed = op.oldTokens.join("").trim();
    if (trimmed.length === 0 || trimmed.length > 2) continue;

    let anchored = false;
    let nextIdx = i + 1;
    while (
      nextIdx < ops.length &&
      ops[nextIdx].type === "equal" &&
      ops[nextIdx].oldTokens.length === 0
    ) {
      nextIdx += 1;
    }
    if (nextIdx < ops.length && ops[nextIdx].type === "equal") {
      const nxt = ops[nextIdx];
      const firstNonWs = nxt.oldTokens.findIndex((t) => !/^\s+$/.test(t));
      if (firstNonWs !== -1) {
        const pulled = nxt.oldTokens.splice(0, firstNonWs + 1);
        nxt.newTokens.splice(0, firstNonWs + 1);
        op.oldTokens.push(...pulled);
        op.newTokens.push(...pulled);
        if (op.oldTokens.length && op.newTokens.length) {
          op.type = "replace";
        }
        anchored = true;
      }
    }

    if (!anchored) {
      let prevIdx = i - 1;
      while (prevIdx >= 0 && ops[prevIdx].type === "equal" && ops[prevIdx].oldTokens.length === 0) {
        prevIdx -= 1;
      }
      if (prevIdx >= 0 && ops[prevIdx].type === "equal") {
        const prev = ops[prevIdx];
        let lastNonWs = -1;
        for (let k = prev.oldTokens.length - 1; k >= 0; k -= 1) {
          if (!/^\s+$/.test(prev.oldTokens[k])) {
            lastNonWs = k;
            break;
          }
        }
        if (lastNonWs !== -1) {
          const pulled = prev.oldTokens.splice(lastNonWs);
          prev.newTokens.splice(lastNonWs);
          op.oldTokens.unshift(...pulled);
          op.newTokens.unshift(...pulled);
          if (op.oldTokens.length && op.newTokens.length) {
            op.type = "replace";
          }
        }
      }
    }
  }

  const nonEmpty = ops.filter((op) => op.oldTokens.length > 0 || op.newTokens.length > 0);
  const merged: RawOp[] = [];
  for (const op of nonEmpty) {
    const prev = merged[merged.length - 1];
    if (prev && prev.type !== "equal" && op.type !== "equal") {
      prev.oldTokens.push(...op.oldTokens);
      prev.newTokens.push(...op.newTokens);
      if (prev.oldTokens.length && prev.newTokens.length) {
        prev.type = "replace";
      } else if (prev.oldTokens.length) {
        prev.type = "delete";
      } else {
        prev.type = "insert";
      }
    } else {
      merged.push(op);
    }
  }
  return merged;
}

export function computeSurgicalDiffOps(before: string, after: string): DiffOp[] {
  if (before === after) {
    return before ? [{ type: "equal", text: before, oldStart: 0, oldEnd: before.length }] : [];
  }
  if (!before) {
    return after ? [{ type: "insert", newText: after, oldStart: 0, oldEnd: 0 }] : [];
  }
  if (!after) {
    return [{ type: "delete", oldText: before, oldStart: 0, oldEnd: before.length }];
  }

  const aTokens = tokenizeWords(before);
  const bTokens = tokenizeWords(after);

  let prefixLen = 0;
  while (
    prefixLen < aTokens.length &&
    prefixLen < bTokens.length &&
    aTokens[prefixLen] === bTokens[prefixLen]
  ) {
    prefixLen += 1;
  }

  let suffixLen = 0;
  while (
    suffixLen < aTokens.length - prefixLen &&
    suffixLen < bTokens.length - prefixLen &&
    aTokens[aTokens.length - 1 - suffixLen] === bTokens[bTokens.length - 1 - suffixLen]
  ) {
    suffixLen += 1;
  }

  const aMid = aTokens.slice(prefixLen, aTokens.length - suffixLen);
  const bMid = bTokens.slice(prefixLen, bTokens.length - suffixLen);

  const combined: RawOp[] = [];
  if (prefixLen > 0) {
    const pToks = aTokens.slice(0, prefixLen);
    combined.push({ type: "equal", oldTokens: pToks, newTokens: pToks });
  }
  combined.push(...lcsMiddleOps(aMid, bMid));
  if (suffixLen > 0) {
    const sToks = aTokens.slice(aTokens.length - suffixLen);
    combined.push({ type: "equal", oldTokens: sToks, newTokens: sToks });
  }

  const normalized = anchorAmbiguousShortOps(
    absorbWordBoundaryPunctuation(trimReplaceWhitespace(coalesceRawOps(combined))),
  );

  const result: DiffOp[] = [];
  let cursor = 0;
  for (const op of normalized) {
    const oldText = op.oldTokens.join("");
    const newText = op.newTokens.join("");
    const oldStart = cursor;
    const oldEnd = cursor + oldText.length;
    cursor = oldEnd;

    if (op.type === "equal") {
      if (oldText) result.push({ type: "equal", text: oldText, oldStart, oldEnd });
    } else if (op.type === "replace") {
      result.push({ type: "replace", oldText, newText, oldStart, oldEnd });
    } else if (op.type === "delete") {
      result.push({ type: "delete", oldText, oldStart, oldEnd });
    } else {
      result.push({ type: "insert", newText, oldStart, oldEnd });
    }
  }

  return result;
}

export function hasMeaningfulEqualAnchor(ops: DiffOp[]): boolean {
  let totalEqualWords = 0;
  for (const op of ops) {
    if (op.type !== "equal") continue;
    const words = (op.text.match(/\S+/g) ?? []).length;
    if (words >= 2) return true;
    totalEqualWords += words;
  }
  return totalEqualWords >= 3;
}

export function changeRatio(ops: DiffOp[], before: string): number {
  const beforeWords = (before.match(/\S+/g) ?? []).length;
  if (beforeWords === 0) return 1;
  let changedWords = 0;
  for (const op of ops) {
    if (op.type === "delete" || op.type === "replace") {
      changedWords += (op.oldText.match(/\S+/g) ?? []).length;
    }
  }
  return changedWords / beforeWords;
}
