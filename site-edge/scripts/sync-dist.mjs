import { cpSync, existsSync, mkdirSync, readdirSync, rmSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const siteEdgeDir = join(dirname(fileURLToPath(import.meta.url)), "..");
const sourceDir = join(siteEdgeDir, "..", "website", "dist");
const targetDir = join(siteEdgeDir, "dist");

if (!existsSync(join(sourceDir, "index.html"))) {
  console.error("website/dist is missing. Run `pnpm --dir website build` first.");
  process.exit(1);
}

rmSync(targetDir, { recursive: true, force: true });
mkdirSync(targetDir, { recursive: true });
cpSync(sourceDir, targetDir, { recursive: true });

const required = [
  "index.html",
  "404.html",
  "sitemap.xml",
  "robots.txt",
  "legal/index.html",
  ".well-known/security.txt",
];
for (const file of required) {
  if (!existsSync(join(targetDir, file))) {
    console.error(`site-edge/dist is missing required file: ${file}`);
    process.exit(1);
  }
}

const countFiles = (dir) =>
  readdirSync(dir, { withFileTypes: true }).reduce(
    (total, entry) =>
      total + (entry.isDirectory() ? countFiles(join(dir, entry.name)) : 1),
    0,
  );

console.log(`Synced website/dist -> site-edge/dist (${countFiles(targetDir)} files).`);
