import { describe, expect, it } from "vitest";
import { SECURITY_HEADERS, securityHeaderRules } from "./securityHeaders";

describe("SECURITY_HEADERS", () => {
  it("exports the exact basic security headers", () => {
    expect(SECURITY_HEADERS).toEqual([
      { key: "X-Content-Type-Options", value: "nosniff" },
      { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
      { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
    ]);
  });

  it("deliberately omits framing, CSP, and HSTS headers", () => {
    const names = SECURITY_HEADERS.map((header) => header.key.toLowerCase());
    expect(names).not.toContain("x-frame-options");
    expect(names).not.toContain("content-security-policy");
    expect(names).not.toContain("strict-transport-security");
  });

  it("applies the headers to every path", () => {
    expect(securityHeaderRules()).toEqual([
      {
        source: "/:path*",
        headers: SECURITY_HEADERS.map((header) => ({ ...header })),
      },
    ]);
  });
});
