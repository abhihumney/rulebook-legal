"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import React, { useCallback, useEffect, useState } from "react";
import { fetchOverview } from "@/lib/api";
import type { OverviewResponse } from "@/lib/types";

interface AppShellProps {
  children: React.ReactNode;
  refreshTrigger?: number;
  narrow?: boolean;
}

export default function AppShell({ children, refreshTrigger = 0, narrow = false }: AppShellProps) {
  const pathname = usePathname();
  const [overview, setOverview] = useState<OverviewResponse | null>(null);
  const [dismissedSetupBanner, setDismissedSetupBanner] = useState(false);

  const loadOverview = useCallback(async () => {
    try {
      const data = await fetchOverview();
      setOverview(data);
    } catch {
      // Page-level views display actionable connection messages if backend is offline.
    }
  }, []);

  useEffect(() => {
    void loadOverview();
  }, [loadOverview, refreshTrigger]);

  const pendingCount = overview?.prs.pending ?? 0;

  return (
    <>
      <header className="topbar">
        <div className="topbar-inner">
          <Link href="/" className="brand">
            <span className="brand-mark" aria-hidden="true">
              R
            </span>
            <span>Rulebook</span>
          </Link>

          <nav className="nav-links" aria-label="Workspace navigation">
            <Link
              href="/"
              className="nav-link"
              aria-current={pathname === "/" ? "page" : undefined}
            >
              Contracts
            </Link>
            <Link
              href="/playbook"
              className="nav-link"
              aria-current={pathname?.startsWith("/playbook") ? "page" : undefined}
            >
              Playbook
            </Link>
            <Link
              href="/prs"
              className="nav-link"
              aria-current={pathname?.startsWith("/prs") ? "page" : undefined}
            >
              Updates
              {pendingCount > 0 && <span className="nav-badge">{pendingCount}</span>}
            </Link>
            <Link
              href="/pilot"
              className="nav-link"
              aria-current={pathname?.startsWith("/pilot") ? "page" : undefined}
            >
              Pilot
            </Link>
            <Link
              href="/onboarding"
              className="nav-link"
              aria-current={pathname?.startsWith("/onboarding") ? "page" : undefined}
            >
              Setup
            </Link>
          </nav>
        </div>
      </header>

      <main className={narrow ? "page-shell-narrow" : "page-shell"}>
        {overview &&
          overview.onboarding &&
          !overview.onboarding.completed &&
          !dismissedSetupBanner &&
          !pathname?.startsWith("/onboarding") && (
            <div className="banner banner-info" role="status" aria-live="polite">
              <span>
                <strong>5-Minute Setup:</strong> Configure your company profile &amp; seed our
                20-clause SaaS Playbook with zero CLI work.
              </span>
              <div className="btn-row">
                <Link href="/onboarding" className="btn btn-primary btn-sm">
                  Start Setup
                </Link>
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={() => setDismissedSetupBanner(true)}
                >
                  Dismiss
                </button>
              </div>
            </div>
          )}

        {children}
      </main>
    </>
  );
}
