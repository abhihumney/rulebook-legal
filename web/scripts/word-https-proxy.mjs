#!/usr/bin/env node
/**
 * Zero-dependency HTTPS reverse proxy for Microsoft Word Add-in local development.
 * Listens on https://localhost:3443 and forwards all requests (including multipart
 * .docx uploads and /api/* routes) to http://127.0.0.1:3000 (Next.js dev server).
 */

import { execFileSync } from "node:child_process";
import fs from "node:fs";
import http from "node:http";
import https from "node:https";
import os from "node:os";
import path from "node:path";

const LISTEN_HOST = process.env.WORD_PROXY_HOST || "127.0.0.1";
const LISTEN_PORT = Number(process.env.WORD_PROXY_PORT || 3443);
const TARGET_HOST = process.env.WORD_TARGET_HOST || "127.0.0.1";
const TARGET_PORT = Number(process.env.WORD_TARGET_PORT || 3000);

function ensureLocalCert() {
  const officeDir = path.join(os.homedir(), ".office-addin-dev-certs");
  const officeCrt = path.join(officeDir, "localhost.crt");
  const officeKey = path.join(officeDir, "localhost.key");
  if (fs.existsSync(officeCrt) && fs.existsSync(officeKey)) {
    return { certPath: officeCrt, keyPath: officeKey, source: "office-addin-dev-certs" };
  }

  const rulebookDir = path.join(os.homedir(), ".rulebook-word-certs");
  const crtPath = path.join(rulebookDir, "localhost.crt");
  const keyPath = path.join(rulebookDir, "localhost.key");
  if (!fs.existsSync(crtPath) || !fs.existsSync(keyPath)) {
    fs.mkdirSync(rulebookDir, { recursive: true });
    const confPath = path.join(rulebookDir, "openssl.cnf");
    fs.writeFileSync(
      confPath,
      [
        "[req]",
        "default_bits = 2048",
        "prompt = no",
        "default_md = sha256",
        "x509_extensions = v3_req",
        "distinguished_name = dn",
        "",
        "[dn]",
        "CN = localhost",
        "",
        "[v3_req]",
        "subjectAltName = @alt_names",
        "basicConstraints = CA:FALSE",
        "keyUsage = digitalSignature, keyEncipherment",
        "extendedKeyUsage = serverAuth",
        "",
        "[alt_names]",
        "DNS.1 = localhost",
        "IP.1 = 127.0.0.1",
      ].join("\n"),
      "utf-8",
    );
    execFileSync(
      "openssl",
      [
        "req",
        "-x509",
        "-nodes",
        "-days",
        "365",
        "-newkey",
        "rsa:2048",
        "-keyout",
        keyPath,
        "-out",
        crtPath,
        "-config",
        confPath,
      ],
      { stdio: "inherit" },
    );
  }
  return { certPath: crtPath, keyPath, source: "rulebook-word-certs" };
}

const { certPath, keyPath, source } = ensureLocalCert();
const tlsOptions = {
  cert: fs.readFileSync(certPath),
  key: fs.readFileSync(keyPath),
};

const server = https.createServer(tlsOptions, (req, res) => {
  const headers = {
    ...req.headers,
    host: `${TARGET_HOST}:${TARGET_PORT}`,
    "x-forwarded-proto": "https",
    "x-forwarded-host": `localhost:${LISTEN_PORT}`,
  };

  const proxyReq = http.request(
    {
      hostname: TARGET_HOST,
      port: TARGET_PORT,
      path: req.url || "/",
      method: req.method,
      headers,
    },
    (proxyRes) => {
      res.writeHead(proxyRes.statusCode || 502, proxyRes.headers);
      proxyRes.pipe(res, { end: true });
    },
  );

  proxyReq.setTimeout(600_000, () => {
    proxyReq.destroy(new Error("Upstream request timed out"));
  });

  proxyReq.on("error", (err) => {
    if (!res.headersSent) {
      res.writeHead(502, { "Content-Type": "application/json" });
    }
    res.end(
      JSON.stringify({
        detail: `Word HTTPS proxy could not reach http://${TARGET_HOST}:${TARGET_PORT} (${err.message}). Make sure 'cd web && pnpm dev' is running.`,
      }),
    );
  });

  req.pipe(proxyReq, { end: true });
});

server.listen(LISTEN_PORT, LISTEN_HOST, () => {
  console.log(`Rulebook Word Add-in HTTPS proxy running at https://localhost:${LISTEN_PORT}/word`);
  console.log(`Forwarding -> http://${TARGET_HOST}:${TARGET_PORT} (cert source: ${source})`);
  if (source === "rulebook-word-certs") {
    console.log(
      `If Chrome/Word warns on self-signed cert, open https://localhost:${LISTEN_PORT}/word once and proceed (or trust ${certPath} in Keychain).`,
    );
  }
});
