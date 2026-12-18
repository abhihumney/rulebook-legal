import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const siteEdgeDir = join(dirname(fileURLToPath(import.meta.url)), "..");
const workerSource = readFileSync(join(siteEdgeDir, "src", "worker.ts"), "utf8");

const workerBlock = workerSource.match(
  /const SECURITY_HEADERS: Record<string, string> = \{([\s\S]*?)\n\};/,
);
assert.ok(workerBlock, "SECURITY_HEADERS block not found in site-edge/src/worker.ts");

const workerHeaders = new Map();
for (const line of workerBlock[1].split("\n")) {
  const match = line.match(/^\s*"([^"]+)":\s*"((?:[^"\\]|\\.)*)",?\s*$/);
  if (match) workerHeaders.set(match[1], match[2].replace(/\\"/g, '"'));
}
assert.ok(workerHeaders.size >= 6, "Expected at least six security headers in worker.ts");

const headersPath = join(siteEdgeDir, "..", "website", "public", "_headers");
const headerLines = readFileSync(headersPath, "utf8").split(/\r?\n/);
const blocks = new Map();
let currentBlock = null;
for (const rawLine of headerLines) {
  const trimmed = rawLine.trim();
  if (!trimmed || trimmed.startsWith("#")) continue;
  if (!/^\s/.test(rawLine)) {
    currentBlock = trimmed;
    blocks.set(currentBlock, new Map());
    continue;
  }
  if (!currentBlock) continue;
  const colon = trimmed.indexOf(":");
  if (colon === -1) continue;
  const key = trimmed.slice(0, colon).trim();
  const value = trimmed.slice(colon + 1).trim();
  blocks.get(currentBlock).set(key, value);
}

const siteHeaders = blocks.get("/*");
assert.ok(siteHeaders, "Missing /* block in website/public/_headers");

const workerObject = Object.fromEntries([...workerHeaders.entries()].sort());
const siteObject = Object.fromEntries([...siteHeaders.entries()].sort());
assert.deepEqual(
  siteObject,
  workerObject,
  "_headers /* headers must match SECURITY_HEADERS in site-edge/src/worker.ts",
);

const assetsBlock = blocks.get("/assets/*");
assert.equal(
  assetsBlock?.get("Cache-Control"),
  "public, max-age=31536000, immutable",
  "/assets/* Cache-Control must stay immutable",
);
const mediaBlock = blocks.get("/media/*");
const expectedMediaCache = "public, max-age=86400, must-revalidate";
assert.equal(
  mediaBlock?.get("Cache-Control"),
  expectedMediaCache,
  "/media/* Cache-Control must match the Worker media cache policy",
);
assert.ok(
  workerSource.includes(`const MEDIA_CACHE_CONTROL = "${expectedMediaCache}";`),
  "Worker MEDIA_CACHE_CONTROL must match /media/* Cache-Control",
);

console.log(
  `Headers in sync: ${workerHeaders.size} security headers, assets immutable, media 1-day must-revalidate.`,
);
