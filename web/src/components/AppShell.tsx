"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import React, { useCallback, useEffect, useState } from "react";
import { addDailyBudget, fetchOverview } from "@/lib/api";
import type { BudgetSnapshot, OverviewResponse } from "@/lib/types";

interface AppShellProps {
  children: React.ReactNode;
  refreshTrigger?: number;
  narrow?: boolean;
  onBudgetChanged?: (budget: BudgetSnapshot) => void;
}

export default function AppShell({
  children,
  refreshTrigger = 0,
  narrow = false,
  onBudgetChanged,
}: AppShellProps) {
  const pathname = usePathname();
  const [overview, setOverview] = useState<OverviewResponse | null>(null);
  const [busyBudget, setBusyBudget] = useState(false);
  const [statusMsg, setStatusMsg] = useState("");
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

  const handleAddBudget = async (amount: number) => {
    setBusyBudget(true);
    setStatusMsg("");
    try {
      const res = await addDailyBudget(amount);
      setOverview((prev) => (prev ? { ...prev, budget: res.budget } : prev));
      setStatusMsg(`Added $${amount.toFixed(0)} to today's review budget.`);
      onBudgetChanged?.(res.budget);
    } catch (err) {
      setStatusMsg(err instanceof Error ? err.message : "Could not update daily budget.");
    } finally {
      setBusyBudget(false);
    }
  };

  const pendingCount = overview?.prs.pending ?? 0;
  const budget = overview?.budget ?? null;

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

        {budget?.exceeded && (
          <div className="banner banner-warning" role="status" aria-live="polite">
            <div>
              <strong>Daily review budget reached</strong> (${budget.today_spend_usd.toFixed(2)} of
              ${budget.daily_budget_usd.toFixed(2)} used today).
            </div>
            <button
              type="button"
              className="btn btn-warning btn-sm"
              disabled={busyBudget}
              onClick={() => void handleAddBudget(10)}
            >
              {busyBudget ? "Adding…" : "+ Add $10 for Today"}
            </button>
          </div>
        )}

        {statusMsg && (
          <div className="banner banner-info" role="status" aria-live="polite">
            <span>{statusMsg}</span>
            <button type="button" className="btn btn-sm" onClick={() => setStatusMsg("")}>
              Dismiss
            </button>
          </div>
        )}

        {children}
      </main>
    </>
  );
}
