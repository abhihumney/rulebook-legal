import { existsSync, readFileSync, readdirSync, statSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const websiteDir = join(dirname(fileURLToPath(import.meta.url)), "..");
const repoDir = join(websiteDir, "..");
const distDir = join(websiteDir, "dist");
const errors = [];
const check = (condition, message) => {
  if (!condition) errors.push(message);
};

// 1. Built CSS keeps both the prefixed and standard nav backdrop-filter.
const assetsDir = join(distDir, "assets");
check(existsSync(assetsDir), "website/dist/assets is missing; run the website build first");
const cssFiles = existsSync(assetsDir)
  ? readdirSync(assetsDir).filter((name) => name.endsWith(".css"))
  : [];
check(cssFiles.length > 0, "No built CSS file found in website/dist/assets");
const builtCss = cssFiles.map((name) => readFileSync(join(assetsDir, name), "utf8")).join("\n");
const navPinned = builtCss.match(/\.nav\.is-pinned\{[^}]*\}/)?.[0] ?? "";
check(
  /[;{]-webkit-backdrop-filter:blur\(18px\)/.test(navPinned),
  "Built .nav.is-pinned is missing -webkit-backdrop-filter: blur(18px)",
);
check(
  /[;{]backdrop-filter:blur\(18px\)/.test(navPinned),
  "Built .nav.is-pinned is missing standard backdrop-filter: blur(18px)",
);

// 2. Built HTML carries none of the retracted claim strings.
const bannedClaims = [
  "zero corruptions across every",
  "four deterministic",
  "Every edit, batch",
  "Delete them whenever",
  "Start in one command",
];
const htmlFiles = [];
const collectHtml = (dir) => {
  if (!existsSync(dir)) return;
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const full = join(dir, entry.name);
    if (entry.isDirectory()) collectHtml(full);
    else if (entry.name.endsWith(".html")) htmlFiles.push(full);
  }
};
collectHtml(distDir);
check(htmlFiles.length >= 3, "Expected at least index.html, 404.html and legal/index.html in website/dist");
for (const file of htmlFiles) {
  const text = readFileSync(file, "utf8").toLowerCase();
  for (const phrase of bannedClaims) {
    check(!text.includes(phrase.toLowerCase()), `Banned claim "${phrase}" found in ${file}`);
  }
}

// 3. Required launch files exist in the built site.
const requiredFiles = [
  "index.html",
  "404.html",
  "legal/index.html",
  ".well-known/security.txt",
  "sitemap.xml",
  "robots.txt",
  "og.png",
];
for (const relative of requiredFiles) {
  const full = join(distDir, relative);
  check(existsSync(full) && statSync(full).size > 0, `Required built file is missing or empty: ${relative}`);
}
const sitemapPath = join(distDir, "sitemap.xml");
if (existsSync(sitemapPath)) {
  const sitemap = readFileSync(sitemapPath, "utf8");
  check(sitemap.includes("<loc>https://getrulebook.com/</loc>"), "sitemap.xml is missing the home URL");
  check(
    sitemap.includes("<loc>https://getrulebook.com/legal/</loc>"),
    "sitemap.xml is missing the /legal/ URL",
  );
}

// 4. website/public/_headers and the Worker security header lists stay in sync.
const parseHeadersFile = (path) => {
  const blocks = new Map();
  if (!existsSync(path)) return blocks;
  let current = null;
  for (const rawLine of readFileSync(path, "utf8").split(/\r?\n/)) {
    const trimmed = rawLine.trim();
    if (!trimmed || trimmed.startsWith("#")) continue;
    if (!/^\s/.test(rawLine)) {
      current = trimmed;
      blocks.set(current, new Map());
      continue;
    }
    if (!current) continue;
    const colon = trimmed.indexOf(":");
    if (colon === -1) continue;
    blocks.get(current).set(trimmed.slice(0, colon).trim(), trimmed.slice(colon + 1).trim());
  }
  return blocks;
};
const headersBlocks = parseHeadersFile(join(websiteDir, "public", "_headers"));
const siteHeaders = headersBlocks.get("/*") ?? new Map();
check(siteHeaders.size >= 6, "website/public/_headers /* block has fewer than six headers");

const distHeadersBlocks = parseHeadersFile(join(distDir, "_headers"));
const distSiteHeaders = distHeadersBlocks.get("/*") ?? new Map();
check(
  JSON.stringify([...distSiteHeaders.entries()].sort()) ===
    JSON.stringify([...siteHeaders.entries()].sort()),
  "Built dist/_headers does not match website/public/_headers",
);

const workerSource = readFileSync(join(repoDir, "site-edge", "src", "worker.ts"), "utf8");
const workerBlock = workerSource.match(
  /const SECURITY_HEADERS: Record<string, string> = \{([\s\S]*?)\n\};/,
);
check(Boolean(workerBlock), "SECURITY_HEADERS block not found in site-edge/src/worker.ts");
if (workerBlock) {
  const workerHeaders = new Map();
  for (const line of workerBlock[1].split("\n")) {
    const match = line.match(/^\s*"([^"]+)":\s*"((?:[^"\\]|\\.)*)",?\s*$/);
    if (match) workerHeaders.set(match[1], match[2].replace(/\\"/g, '"'));
  }
  check(
    JSON.stringify([...workerHeaders.entries()].sort()) ===
      JSON.stringify([...siteHeaders.entries()].sort()),
    "_headers /* headers must match SECURITY_HEADERS in site-edge/src/worker.ts",
  );
}

// 5. ARIA patterns: Word tabs, terminal tabs and provider toggle group.
const sourceHtml = readFileSync(join(websiteDir, "index.html"), "utf8");
const sourceJs = readFileSync(join(websiteDir, "src", "main.js"), "utf8");
for (const state of ["cleanup", "decision", "ready"]) {
  const id = `wtab-${state}`;
  const button = sourceHtml.match(new RegExp(`<button[^>]*id="${id}"[^>]*>`))?.[0] ?? "";
  check(button.includes('role="tab"'), `${id} must be a role=tab button`);
  check(button.includes('aria-controls="word-mock"'), `${id} must control word-mock`);
}
check(
  /<div class="word-mock" id="word-mock"[^>]*role="tabpanel"[^>]*aria-labelledby="wtab-cleanup"/.test(
    sourceHtml,
  ),
  "word-mock must be a tabpanel labelled by wtab-cleanup",
);
check(
  sourceJs.includes("wordMock.setAttribute('aria-labelledby', `wtab-${state}`)"),
  "Word tab activation must update the panel aria-labelledby",
);
for (const key of ["docker", "local", "cli"]) {
  const id = `ttab-${key}`;
  const button = sourceHtml.match(new RegExp(`<button[^>]*id="${id}"[^>]*>`))?.[0] ?? "";
  check(button.includes('role="tab"'), `${id} must be a role=tab button`);
  check(button.includes('aria-controls="terminal-panel"'), `${id} must control terminal-panel`);
}
check(
  /id="terminal-panel"[^>]*role="tabpanel"[^>]*aria-labelledby="ttab-docker"/.test(sourceHtml),
  "terminal-panel must be a tabpanel labelled by ttab-docker",
);
check(
  sourceJs.includes("termPanel.setAttribute('aria-labelledby', btn.id)"),
  "Terminal tab activation must update the panel aria-labelledby",
);
check(
  /class="provider-chips" role="group" aria-label="Choose a model provider"/.test(sourceHtml),
  "Provider selector must be a role=group toggle-button group",
);
check(
  !/class="provider-chips" role="tablist"/.test(sourceHtml),
  "Provider selector must not use an incomplete tablist",
);
check(
  sourceJs.includes("selectPressed(chips, chips.find((c) => c.dataset.provider === key))"),
  "Provider activation must update aria-pressed",
);
check(
  sourceJs.includes("menuLabel.textContent = 'Close'") &&
    sourceJs.includes("menuLabel.textContent = 'Menu'"),
  "Mobile menu button label must switch between Menu and Close",
);

// 6. Font floor sanity: no explicit built CSS font-size below 10px.
const smallFont = builtCss.match(/font-size:\s*(?:[0-9](?:\.[0-9]+)?)px/);
check(!smallFont, `Built CSS contains a font-size below 10px: ${smallFont?.[0] ?? ""}`);

if (errors.length > 0) {
  console.error(`Website checks failed (${errors.length}):`);
  for (const error of errors) console.error(`- ${error}`);
  process.exit(1);
}
console.log(
  `Website checks passed: nav blur, ${bannedClaims.length} banned claims, ${requiredFiles.length} required files, headers sync, ARIA patterns, font floor.`,
);
