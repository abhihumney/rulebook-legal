"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import React, { useCallback, useEffect, useId, useMemo, useRef, useState } from "react";
import AppShell from "@/components/AppShell";
import LLMSettingsPanel from "@/components/LLMSettingsPanel";
import {
  completeOnboarding,
  deleteOnboardingDoc,
  fetchOnboardingJob,
  fetchOnboardingProfile,
  isNotFoundError,
  startOnboardingJob,
} from "@/lib/api";
import type {
  CompanyProfile,
  OnboardingCompleteResponse,
  OnboardingDocument,
  OnboardingJobStatus,
  OnboardingTier,
} from "@/lib/types";

type WizardStep = 1 | 2 | 3 | 4;

interface StagedUpload {
  id: string;
  file: File;
  kind: "template" | "deal";
}

const DEFAULT_PROFILE: CompanyProfile = {
  company_legal_name: "",
  our_role: "vendor",
  legal_notice_email: "",
  preferred_governing_law: "Delaware",
  acceptable_venues: ["California", "New York"],
  exclude_un_cisg: true,
  liability_cap: "1x 12-month fees",
  super_cap: "2x 12-month fees (max $1M) for security/indemnity",
  insurance_cgl_limit: "$1M per occurrence / $2M aggregate",
  insurance_cyber_eo_limit: "$5M Cyber & Tech E&O",
  payment_terms_preferred: "Net 30",
  payment_terms_fallback: "Net 60",
  billing_cadence: "Annual in advance",
  security_certifications: ["SOC 2 Type II"],
  no_llm_training_on_customer_data: true,
  retain_anonymized_telemetry: true,
  sla_uptime: "99.9%",
  support_response_standard: "4 business hours",
  support_response_paid: "1 hour (Paid Platinum)",
  sla_credit_cap: "10%–25% of monthly subscription fees",
  onboarding_completed: false,
  onboarding_tier: "none",
  uploaded_docs_count: 0,
  updated_at: "",
};

const TIER_CARDS: Array<{
  tier: OnboardingTier;
  range: string;
  title: string;
  desc: string;
}> = [
  {
    tier: "profile_only",
    range: "0 docs",
    title: "Instant Cold-Start",
    desc: "Ready immediately via your Company Profile + 20-clause SaaS baseline.",
  },
  {
    tier: "single_doc",
    range: "1 doc",
    title: "House Style & Definitions",
    desc: "Learns house style, baseline definitions, and preferred contract phrasing.",
  },
  {
    tier: "recommended_deals",
    range: "3–5 recent deals (Recommended)",
    title: "Fallbacks & Precedents",
    desc: "Extracts real fallback ranges and internal precedent citations from deals.",
  },
  {
    tier: "corpus",
    range: "6–10+ docs",
    title: "Full Corpus + Recency",
    desc: "Prioritizes your newest executed agreements and tracked redlines first.",
  },
];

function guessFileKind(filename: string): "template" | "deal" {
  return /\b(?:template|standard|form|our[_\s-]*msa|blank)\b/i.test(filename) ? "template" : "deal";
}

function tierForCount(count: number): OnboardingTier {
  if (count <= 0) return "profile_only";
  if (count === 1) return "single_doc";
  if (count <= 5) return "recommended_deals";
  return "corpus";
}

function tierBadgeLabel(tier: OnboardingTier): string {
  if (tier === "profile_only") return "0 Docs · Cold-Start Ready";
  if (tier === "single_doc") return "1 Doc · House Style";
  if (tier === "recommended_deals") return "3–5 Deals · Fallbacks & Precedents";
  if (tier === "corpus") return "Full Corpus · Recency Prioritized";
  return "Setup Pending";
}

export default function OnboardingWizardPage() {
  const router = useRouter();
  const [step, setStep] = useState<WizardStep>(1);
  const [profile, setProfile] = useState<CompanyProfile>(DEFAULT_PROFILE);
  const [venuesInput, setVenuesInput] = useState("California, New York");
  const [certsInput, setCertsInput] = useState("SOC 2 Type II");
  const [existingDocs, setExistingDocs] = useState<OnboardingDocument[]>([]);
  const [existingPlaybookCount, setExistingPlaybookCount] = useState(0);

  const [stagedFiles, setStagedFiles] = useState<StagedUpload[]>([]);
  const [dragActive, setDragActive] = useState(false);
  const [playbookMode, setPlaybookMode] = useState<"merge" | "replace">("merge");
  const [useAiMining, setUseAiMining] = useState(false);

  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [activeJob, setActiveJob] = useState<OnboardingJobStatus | null>(null);
  const [result, setResult] = useState<OnboardingCompleteResponse | null>(null);
  const [previewSearch, setPreviewSearch] = useState("");
  const [errorMsg, setErrorMsg] = useState("");
  const [statusMsg, setStatusMsg] = useState("");
  const [refreshTick, setRefreshTick] = useState(0);

  // Accessibility validation state synced on blur / submit
  const [touchedFields, setTouchedFields] = useState<Record<string, boolean>>({});
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});

  const step1HeadingRef = useRef<HTMLHeadingElement>(null);
  const step2HeadingRef = useRef<HTMLHeadingElement>(null);
  const step3HeadingRef = useRef<HTMLHeadingElement>(null);
  const step4HeadingRef = useRef<HTMLHeadingElement>(null);
  const companyInputRef = useRef<HTMLInputElement>(null);
  const emailInputRef = useRef<HTMLInputElement>(null);

  const companyNameId = useId();
  const companyErrId = useId();
  const legalEmailId = useId();
  const legalEmailErrId = useId();
  const govLawId = useId();
  const venuesId = useId();
  const capId = useId();
  const superCapId = useId();
  const cglId = useId();
  const cyberId = useId();
  const payPrefId = useId();
  const payFallbackId = useId();
  const billingId = useId();
  const certsId = useId();
  const slaUptimeId = useId();
  const respStdId = useId();
  const respPaidId = useId();
  const creditCapId = useId();
  const uploadInputId = useId();
  const previewSearchId = useId();

  const loadInitial = useCallback(async () => {
    setLoading(true);
    try {
      const data = await fetchOnboardingProfile();
      setProfile(data.profile);
      setVenuesInput(data.profile.acceptable_venues.join(", "));
      setCertsInput(data.profile.security_certifications.join(", "));
      setExistingDocs(data.docs);
      setExistingPlaybookCount(data.playbook_rule_count);
    } catch (err) {
      setErrorMsg(
        err instanceof Error
          ? `Could not load onboarding settings (${err.message}).`
          : "Could not load onboarding settings.",
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadInitial();
  }, [loadInitial]);

  const moveToStep = useCallback((next: WizardStep) => {
    setStep(next);
    window.setTimeout(() => {
      if (next === 1) step1HeadingRef.current?.focus();
      if (next === 2) step2HeadingRef.current?.focus();
      if (next === 3) step3HeadingRef.current?.focus();
      if (next === 4) step4HeadingRef.current?.focus();
    }, 0);
  }, []);

  const validateProfileFields = (
    candidate: CompanyProfile,
    onlyField?: "company_legal_name" | "legal_notice_email",
  ): Record<string, string> => {
    const nextErrors = { ...fieldErrors };
    if (!onlyField || onlyField === "company_legal_name") {
      if (!candidate.company_legal_name.trim()) {
        nextErrors.company_legal_name = "Enter your company's legal entity name.";
      } else {
        delete nextErrors.company_legal_name;
      }
    }
    if (!onlyField || onlyField === "legal_notice_email") {
      const email = candidate.legal_notice_email.trim();
      if (!email || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
        nextErrors.legal_notice_email =
          "Enter a valid legal notice email (e.g. legal@company.com).";
      } else {
        delete nextErrors.legal_notice_email;
      }
    }
    return nextErrors;
  };

  const handleStep1Submit = (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg("");
    setTouchedFields({ company_legal_name: true, legal_notice_email: true });
    const errs = validateProfileFields(profile);
    setFieldErrors(errs);
    if (Object.keys(errs).length > 0) {
      if (errs.company_legal_name) companyInputRef.current?.focus();
      else if (errs.legal_notice_email) emailInputRef.current?.focus();
      return;
    }

    const syncedProfile: CompanyProfile = {
      ...profile,
      company_legal_name: profile.company_legal_name.trim(),
      legal_notice_email: profile.legal_notice_email.trim(),
      acceptable_venues: venuesInput
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean),
      security_certifications: certsInput
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean),
    };
    setProfile(syncedProfile);
    moveToStep(3);
  };

  const addFiles = (incoming: FileList | File[] | null) => {
    if (!incoming) return;
    const allowed: StagedUpload[] = [];
    const rejected: string[] = [];
    Array.from(incoming).forEach((f) => {
      const lower = f.name.toLowerCase();
      if (lower.endsWith(".docx") || lower.endsWith(".pdf")) {
        allowed.push({
          id: `${f.name}-${f.size}-${Math.random().toString(36).slice(2, 7)}`,
          file: f,
          kind: guessFileKind(f.name),
        });
      } else {
        rejected.push(f.name);
      }
    });
    if (rejected.length > 0) {
      setErrorMsg(
        `Skipped unsupported file(s): ${rejected.join(", ")}. Only .docx and .pdf are supported.`,
      );
    } else {
      setErrorMsg("");
    }
    if (allowed.length > 0) {
      setStagedFiles((prev) => {
        const seen = new Set(prev.map((p) => `${p.file.name}:${p.file.size}`));
        const deduped = allowed.filter((a) => !seen.has(`${a.file.name}:${a.file.size}`));
        return [...prev, ...deduped];
      });
    }
  };

  const toggleFileKind = (id: string) => {
    setStagedFiles((prev) =>
      prev.map((item) =>
        item.id === id ? { ...item, kind: item.kind === "template" ? "deal" : "template" } : item,
      ),
    );
  };

  const removeStagedFile = (id: string) => {
    setStagedFiles((prev) => prev.filter((item) => item.id !== id));
  };

  const handleDeleteExistingDoc = async (docId: string, filename: string) => {
    setErrorMsg("");
    try {
      await deleteOnboardingDoc(docId);
      setExistingDocs((prev) => prev.filter((d) => d.doc_id !== docId));
      setStatusMsg(`Removed "${filename}" and deleted its stored file.`);
      setRefreshTick((t) => t + 1);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Could not delete document.");
    }
  };

  const totalDocsPlanned = existingDocs.length + stagedFiles.length;
  const activeTier = tierForCount(totalDocsPlanned);

  const buildOnboardingFormData = (skipFiles: boolean): FormData => {
    const syncedProfile: CompanyProfile = {
      ...profile,
      company_legal_name: profile.company_legal_name.trim(),
      legal_notice_email: profile.legal_notice_email.trim(),
      acceptable_venues: venuesInput
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean),
      security_certifications: certsInput
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean),
    };
    const fd = new FormData();
    fd.append("profile_json", JSON.stringify(syncedProfile));
    fd.append("playbook_mode", existingPlaybookCount > 0 ? playbookMode : "replace");
    fd.append(
      "use_ai_mining",
      !skipFiles && useAiMining && stagedFiles.length > 0 ? "true" : "false",
    );

    const kindsMap: Record<string, "template" | "deal"> = {};
    if (!skipFiles) {
      stagedFiles.forEach((item) => {
        fd.append("files", item.file);
        kindsMap[item.file.name] = item.kind;
      });
    }
    fd.append("file_kinds_json", JSON.stringify(kindsMap));
    return fd;
  };

  const finalizeSuccess = useCallback(
    (res: OnboardingCompleteResponse) => {
      setResult(res);
      setProfile(res.profile);
      setExistingDocs(res.docs);
      setExistingPlaybookCount(res.playbook_rule_count);
      setStagedFiles([]);
      setActiveJob(null);
      setRefreshTick((t) => t + 1);
      setStatusMsg(
        `Playbook ready: ${res.playbook_rule_count} policies configured (${tierBadgeLabel(res.tier)}).`,
      );
      moveToStep(4);
    },
    [moveToStep],
  );

  const handleRunOnboarding = async (skipFiles = false) => {
    setErrorMsg("");
    setStatusMsg("");
    setSubmitting(true);
    const shouldAsync = !skipFiles && useAiMining && stagedFiles.length > 0;
    try {
      const fd = buildOnboardingFormData(skipFiles);
      if (shouldAsync) {
        const job = await startOnboardingJob(fd);
        setActiveJob(job);
      } else {
        const res = await completeOnboarding(fd);
        finalizeSuccess(res);
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Could not build your Playbook.");
    } finally {
      if (!shouldAsync) {
        setSubmitting(false);
      }
    }
  };

  const activeJobId = activeJob?.job_id ?? "";
  const activeJobStatus = activeJob?.status ?? "";

  useEffect(() => {
    if (!activeJobId || activeJobStatus !== "running") return;
    let cancelled = false;
    const poll = window.setInterval(async () => {
      try {
        const latest = await fetchOnboardingJob(activeJobId);
        if (cancelled) return;
        if (latest.status === "completed" && latest.result) {
          setSubmitting(false);
          finalizeSuccess(latest.result);
        } else if (latest.status === "failed") {
          setSubmitting(false);
          setActiveJob(null);
          setErrorMsg(latest.error || "Playbook mining job failed.");
        } else {
          setActiveJob(latest);
        }
      } catch (err) {
        if (cancelled) return;
        if (isNotFoundError(err)) {
          setSubmitting(false);
          setActiveJob(null);
          setErrorMsg(
            "This setup job is no longer available (it may have expired or the server restarted). Submit again to retry.",
          );
          return;
        }
        // Retry next tick
      }
    }, 1000);
    return () => {
      cancelled = true;
      window.clearInterval(poll);
    };
  }, [activeJobId, activeJobStatus, finalizeSuccess]);

  const filteredPreviewRules = useMemo(() => {
    const q = previewSearch.trim().toLowerCase();
    const list = result?.preview_rules ?? [];
    if (!q) return list;
    return list.filter(
      (r) =>
        r.title.toLowerCase().includes(q) ||
        r.preferred_position.toLowerCase().includes(q) ||
        r.standard_language.toLowerCase().includes(q),
    );
  }, [result, previewSearch]);

  return (
    <AppShell narrow refreshTrigger={refreshTick}>
      <div>
        <h1 style={{ margin: 0, fontSize: "1.9rem" }}>5-Minute Rulebook Setup</h1>
        <p className="muted" style={{ margin: "0.25rem 0 0" }}>
          Configure your company&apos;s commercial defaults and seed an opinionated 20-clause SaaS
          Playbook - no CLI required.
        </p>
      </div>

      {/* Progress Stepper */}
      <nav aria-label="Onboarding progress">
        <ol className="step-nav">
          {[
            { num: 1 as WizardStep, label: "1. Connect AI Model" },
            { num: 2 as WizardStep, label: "2. Company Profile" },
            { num: 3 as WizardStep, label: "3. Historical Agreements" },
            { num: 4 as WizardStep, label: "4. Playbook Ready" },
          ].map((item) => {
            const state = step === item.num ? "active" : step > item.num ? "done" : "todo";
            return (
              <li
                key={item.num}
                className={`step-pill step-${state}`}
                aria-current={step === item.num ? "step" : undefined}
              >
                <button
                  type="button"
                  className="step-pill-btn"
                  disabled={item.num === 4 && !result}
                  onClick={() => {
                    if (item.num < 4 || result) moveToStep(item.num);
                  }}
                >
                  {item.label}
                </button>
              </li>
            );
          })}
        </ol>
      </nav>

      {errorMsg && (
        <div className="banner banner-danger" role="alert">
          <span>{errorMsg}</span>
          <button type="button" className="btn btn-sm" onClick={() => setErrorMsg("")}>
            Dismiss
          </button>
        </div>
      )}

      {statusMsg && (
        <div className="banner banner-success" role="status" aria-live="polite">
          <span>{statusMsg}</span>
          <button type="button" className="btn btn-sm" onClick={() => setStatusMsg("")}>
            Dismiss
          </button>
        </div>
      )}

      {loading ? (
        <div className="surface-card">
          <p className="muted" style={{ margin: 0 }}>
            Loading your company profile…
          </p>
        </div>
      ) : (
        <>
          {/* STEP 1: Connect AI Model */}
          <section hidden={step !== 1} aria-labelledby="step1-heading">
            <LLMSettingsPanel
              mode="onboarding"
              headingId="step1-heading"
              headingRef={step1HeadingRef}
              onConfigured={() => setRefreshTick((t) => t + 1)}
              onContinue={() => moveToStep(2)}
              onSkip={() => moveToStep(2)}
            />
          </section>

          {/* STEP 2: Company Profile */}
          <section hidden={step !== 2} aria-labelledby="step2-heading">
            <form
              noValidate
              className="surface-card form-stack"
              aria-labelledby="step2-heading"
              onSubmit={handleStep1Submit}
            >
              <div>
                <h2
                  id="step2-heading"
                  ref={step2HeadingRef}
                  tabIndex={-1}
                  style={{ margin: 0, fontSize: "1.45rem" }}
                >
                  Step 2: Company Profile (8 Factual Defaults)
                </h2>
                <p className="muted" style={{ margin: "0.25rem 0 0" }}>
                  Pre-filled with standard Series A/B B2B SaaS defaults. Your exact values replace
                  placeholders like <code>[Vendor Legal Email]</code> automatically during
                  redlining.
                </p>
              </div>

              <fieldset className="form-stack">
                <legend>1. Identity &amp; Legal Notice Email</legend>
                <div className="form-grid-2">
                  <div className="field">
                    <label htmlFor={companyNameId}>
                      Company Legal Name <span aria-hidden="true">*</span>
                    </label>
                    <input
                      ref={companyInputRef}
                      id={companyNameId}
                      name="company_legal_name"
                      type="text"
                      required
                      placeholder="e.g., Acme Cloud, Inc."
                      value={profile.company_legal_name}
                      aria-invalid={
                        touchedFields.company_legal_name && fieldErrors.company_legal_name
                          ? "true"
                          : "false"
                      }
                      aria-describedby={
                        touchedFields.company_legal_name && fieldErrors.company_legal_name
                          ? companyErrId
                          : undefined
                      }
                      onChange={(e) => {
                        const updated = { ...profile, company_legal_name: e.target.value };
                        setProfile(updated);
                        if (fieldErrors.company_legal_name) {
                          setFieldErrors(validateProfileFields(updated, "company_legal_name"));
                        }
                      }}
                      onBlur={() => {
                        setTouchedFields((t) => ({ ...t, company_legal_name: true }));
                        setFieldErrors(validateProfileFields(profile, "company_legal_name"));
                      }}
                    />
                    {touchedFields.company_legal_name && fieldErrors.company_legal_name && (
                      <span id={companyErrId} className="field-error">
                        {fieldErrors.company_legal_name}
                      </span>
                    )}
                  </div>

                  <div className="field">
                    <label htmlFor={legalEmailId}>
                      Legal Notice Email <span aria-hidden="true">*</span>
                    </label>
                    <input
                      ref={emailInputRef}
                      id={legalEmailId}
                      name="legal_notice_email"
                      type="email"
                      required
                      autoComplete="email"
                      autoCorrect="off"
                      autoCapitalize="none"
                      spellCheck={false}
                      placeholder="e.g., legal@acme.com"
                      value={profile.legal_notice_email}
                      aria-invalid={
                        touchedFields.legal_notice_email && fieldErrors.legal_notice_email
                          ? "true"
                          : "false"
                      }
                      aria-describedby={
                        touchedFields.legal_notice_email && fieldErrors.legal_notice_email
                          ? legalEmailErrId
                          : undefined
                      }
                      onChange={(e) => {
                        const updated = { ...profile, legal_notice_email: e.target.value };
                        setProfile(updated);
                        if (fieldErrors.legal_notice_email) {
                          setFieldErrors(validateProfileFields(updated, "legal_notice_email"));
                        }
                      }}
                      onBlur={() => {
                        setTouchedFields((t) => ({ ...t, legal_notice_email: true }));
                        setFieldErrors(validateProfileFields(profile, "legal_notice_email"));
                      }}
                    />
                    {touchedFields.legal_notice_email && fieldErrors.legal_notice_email && (
                      <span id={legalEmailErrId} className="field-error">
                        {fieldErrors.legal_notice_email}
                      </span>
                    )}
                  </div>
                </div>

                <fieldset>
                  <legend>Primary Contract Role</legend>
                  <div className="radio-group">
                    <label className="radio-option">
                      <input
                        type="radio"
                        name="our_role"
                        value="vendor"
                        checked={profile.our_role === "vendor"}
                        onChange={() => setProfile({ ...profile, our_role: "vendor" })}
                      />
                      <span>Vendor / SaaS Provider (Default)</span>
                    </label>
                    <label className="radio-option">
                      <input
                        type="radio"
                        name="our_role"
                        value="customer"
                        checked={profile.our_role === "customer"}
                        onChange={() => setProfile({ ...profile, our_role: "customer" })}
                      />
                      <span>Customer / Procurement Buyer</span>
                    </label>
                  </div>
                </fieldset>
              </fieldset>

              <fieldset className="form-stack">
                <legend>2. Governing Law &amp; Acceptable Venues</legend>
                <div className="form-grid-2">
                  <div className="field">
                    <label htmlFor={govLawId}>Preferred Governing Law</label>
                    <input
                      id={govLawId}
                      name="preferred_governing_law"
                      type="text"
                      value={profile.preferred_governing_law}
                      onChange={(e) =>
                        setProfile({ ...profile, preferred_governing_law: e.target.value })
                      }
                    />
                  </div>
                  <div className="field">
                    <label htmlFor={venuesId}>Acceptable Fallback Venues (comma-separated)</label>
                    <input
                      id={venuesId}
                      name="acceptable_venues"
                      type="text"
                      value={venuesInput}
                      onChange={(e) => setVenuesInput(e.target.value)}
                    />
                  </div>
                </div>
                <label className="radio-option">
                  <input
                    type="checkbox"
                    checked={profile.exclude_un_cisg}
                    onChange={(e) => setProfile({ ...profile, exclude_un_cisg: e.target.checked })}
                  />
                  <span>
                    Exclude UN CISG (Convention on Contracts for the International Sale of Goods)
                  </span>
                </label>
              </fieldset>

              <fieldset className="form-stack">
                <legend>3. Liability Caps &amp; Active Insurance COI Limits</legend>
                <div className="form-grid-2">
                  <div className="field">
                    <label htmlFor={capId}>Standard Liability Cap</label>
                    <input
                      id={capId}
                      name="liability_cap"
                      type="text"
                      value={profile.liability_cap}
                      onChange={(e) => setProfile({ ...profile, liability_cap: e.target.value })}
                    />
                  </div>
                  <div className="field">
                    <label htmlFor={superCapId}>Security / Indemnity Super-Cap</label>
                    <input
                      id={superCapId}
                      name="super_cap"
                      type="text"
                      value={profile.super_cap}
                      onChange={(e) => setProfile({ ...profile, super_cap: e.target.value })}
                    />
                  </div>
                  <div className="field">
                    <label htmlFor={cglId}>Commercial General Liability (CGL) COI Limit</label>
                    <input
                      id={cglId}
                      name="insurance_cgl_limit"
                      type="text"
                      value={profile.insurance_cgl_limit}
                      onChange={(e) =>
                        setProfile({ ...profile, insurance_cgl_limit: e.target.value })
                      }
                    />
                  </div>
                  <div className="field">
                    <label htmlFor={cyberId}>Cyber &amp; Tech E&amp;O COI Limit</label>
                    <input
                      id={cyberId}
                      name="insurance_cyber_eo_limit"
                      type="text"
                      value={profile.insurance_cyber_eo_limit}
                      onChange={(e) =>
                        setProfile({ ...profile, insurance_cyber_eo_limit: e.target.value })
                      }
                    />
                  </div>
                </div>
              </fieldset>

              <fieldset className="form-stack">
                <legend>4. Payment Terms, Data / AI Posture &amp; SLA Support</legend>
                <div className="form-grid-2">
                  <div className="field">
                    <label htmlFor={payPrefId}>Preferred Payment Terms</label>
                    <input
                      id={payPrefId}
                      name="payment_terms_preferred"
                      type="text"
                      value={profile.payment_terms_preferred}
                      onChange={(e) =>
                        setProfile({ ...profile, payment_terms_preferred: e.target.value })
                      }
                    />
                  </div>
                  <div className="field">
                    <label htmlFor={payFallbackId}>Enterprise Fallback Payment Terms</label>
                    <input
                      id={payFallbackId}
                      name="payment_terms_fallback"
                      type="text"
                      value={profile.payment_terms_fallback}
                      onChange={(e) =>
                        setProfile({ ...profile, payment_terms_fallback: e.target.value })
                      }
                    />
                  </div>
                  <div className="field">
                    <label htmlFor={billingId}>Standard Billing Cadence</label>
                    <input
                      id={billingId}
                      name="billing_cadence"
                      type="text"
                      value={profile.billing_cadence}
                      onChange={(e) => setProfile({ ...profile, billing_cadence: e.target.value })}
                    />
                  </div>
                  <div className="field">
                    <label htmlFor={certsId}>Security Certifications (comma-separated)</label>
                    <input
                      id={certsId}
                      name="security_certifications"
                      type="text"
                      value={certsInput}
                      onChange={(e) => setCertsInput(e.target.value)}
                    />
                  </div>
                  <div className="field">
                    <label htmlFor={slaUptimeId}>Standard Uptime SLA</label>
                    <input
                      id={slaUptimeId}
                      name="sla_uptime"
                      type="text"
                      value={profile.sla_uptime}
                      onChange={(e) => setProfile({ ...profile, sla_uptime: e.target.value })}
                    />
                  </div>
                  <div className="field">
                    <label htmlFor={creditCapId}>Monthly SLA Credit Cap</label>
                    <input
                      id={creditCapId}
                      name="sla_credit_cap"
                      type="text"
                      value={profile.sla_credit_cap}
                      onChange={(e) => setProfile({ ...profile, sla_credit_cap: e.target.value })}
                    />
                  </div>
                  <div className="field">
                    <label htmlFor={respStdId}>Standard Support Response</label>
                    <input
                      id={respStdId}
                      name="support_response_standard"
                      type="text"
                      value={profile.support_response_standard}
                      onChange={(e) =>
                        setProfile({ ...profile, support_response_standard: e.target.value })
                      }
                    />
                  </div>
                  <div className="field">
                    <label htmlFor={respPaidId}>Paid / Platinum Support Response</label>
                    <input
                      id={respPaidId}
                      name="support_response_paid"
                      type="text"
                      value={profile.support_response_paid}
                      onChange={(e) =>
                        setProfile({ ...profile, support_response_paid: e.target.value })
                      }
                    />
                  </div>
                </div>

                <div className="btn-row" style={{ gap: "1.25rem" }}>
                  <label className="radio-option">
                    <input
                      type="checkbox"
                      checked={profile.no_llm_training_on_customer_data}
                      onChange={(e) =>
                        setProfile({
                          ...profile,
                          no_llm_training_on_customer_data: e.target.checked,
                        })
                      }
                    />
                    <span>No LLM training on Customer Data</span>
                  </label>
                  <label className="radio-option">
                    <input
                      type="checkbox"
                      checked={profile.retain_anonymized_telemetry}
                      onChange={(e) =>
                        setProfile({
                          ...profile,
                          retain_anonymized_telemetry: e.target.checked,
                        })
                      }
                    />
                    <span>Retain aggregated/anonymized usage telemetry</span>
                  </label>
                </div>
              </fieldset>

              <div
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                  gap: "0.75rem",
                  paddingTop: "0.25rem",
                }}
              >
                <div className="btn-row">
                  <button type="button" className="btn" onClick={() => moveToStep(1)}>
                    ← Back to AI Model
                  </button>
                  <button
                    type="button"
                    className="btn btn-ghost btn-sm"
                    onClick={() => {
                      if (typeof window !== "undefined") {
                        window.sessionStorage.setItem("rulebook_skip_onboarding", "1");
                      }
                      router.push("/");
                    }}
                  >
                    Skip setup for now
                  </button>
                </div>
                <button type="submit" className="btn btn-primary" enterKeyHint="next">
                  Continue to Historical Agreements →
                </button>
              </div>
            </form>
          </section>

          {/* STEP 3: Flexible Historical Agreement Upload */}
          <section hidden={step !== 3} aria-labelledby="step3-heading" className="form-stack">
            <div className="surface-card form-stack">
              <div
                style={{
                  display: "flex",
                  flexWrap: "wrap",
                  alignItems: "flex-start",
                  justifyContent: "space-between",
                  gap: "0.75rem",
                }}
              >
                <div>
                  <h2
                    id="step3-heading"
                    ref={step3HeadingRef}
                    tabIndex={-1}
                    style={{ margin: 0, fontSize: "1.45rem" }}
                  >
                    Step 3: Historical Agreements (Optional: 0 to 10+ Docs)
                  </h2>
                  <p className="muted" style={{ margin: "0.25rem 0 0" }}>
                    Upload past redlined <code>.docx</code> deals (with Track Changes and comments
                    if you have them) OR finished executed agreements without comments so Rulebook
                    learns your firm&apos;s real fallback positions, house phrasing, and precedent
                    citations. You can also upload your standard MSA template or skip with 0 docs to
                    launch immediately.
                  </p>
                  <p className="hint" style={{ margin: "0.3rem 0 0" }}>
                    Privacy: margin comments stay local in the default $0 mode and are only sent to
                    your configured LLM provider if you enable Deep AI Fallback Mining below.
                  </p>
                </div>
                <span className="badge badge-draft">{tierBadgeLabel(activeTier)}</span>
              </div>

              {/* 4-Tier Capability Ladder */}
              <div className="tier-grid" aria-label="Onboarding document tiers">
                {TIER_CARDS.map((card) => {
                  const isActive = activeTier === card.tier;
                  return (
                    <div
                      key={card.tier}
                      className={`tier-card ${isActive ? "tier-card-active" : ""}`}
                    >
                      <div
                        style={{
                          display: "flex",
                          alignItems: "center",
                          justifyContent: "space-between",
                          gap: "0.4rem",
                        }}
                      >
                        <strong style={{ fontSize: "0.86rem" }}>{card.range}</strong>
                        {isActive && <span className="badge badge-approved">Active</span>}
                      </div>
                      <div style={{ fontWeight: 600, marginTop: "0.25rem" }}>{card.title}</div>
                      <p className="hint" style={{ margin: "0.25rem 0 0" }}>
                        {card.desc}
                      </p>
                    </div>
                  );
                })}
              </div>

              {/* Dropzone */}
              <div
                className={`dropzone ${dragActive ? "active" : ""}`}
                onDragOver={(e) => {
                  e.preventDefault();
                  setDragActive(true);
                }}
                onDragLeave={() => setDragActive(false)}
                onDrop={(e) => {
                  e.preventDefault();
                  setDragActive(false);
                  addFiles(e.dataTransfer.files);
                }}
              >
                <p style={{ margin: "0 0 0.35rem", fontWeight: 600 }}>
                  Drop .docx or .pdf agreements here
                </p>
                <p className="hint" style={{ margin: "0 0 0.85rem" }}>
                  Standard templates, redlined <code>.docx</code> rounds with Track Changes &amp;
                  comments (optional, best signal), or executed agreements. Multi-file selection
                  supported.
                </p>
                <input
                  id={uploadInputId}
                  type="file"
                  multiple
                  accept=".docx,.pdf"
                  className="visually-hidden"
                  onChange={(e) => addFiles(e.target.files)}
                />
                <label htmlFor={uploadInputId} className="btn">
                  Choose Agreements (.docx / .pdf)
                </label>
              </div>

              {/* Staged Upload Queue */}
              {stagedFiles.length > 0 && (
                <div className="form-stack">
                  <div
                    style={{
                      display: "flex",
                      justifyContent: "space-between",
                      alignItems: "center",
                    }}
                  >
                    <strong>Files Queued for Ingestion ({stagedFiles.length})</strong>
                    <button
                      type="button"
                      className="btn btn-ghost btn-sm"
                      onClick={() => setStagedFiles([])}
                    >
                      Clear Queue
                    </button>
                  </div>
                  <div className="form-stack" style={{ gap: "0.5rem" }}>
                    {stagedFiles.map((item) => (
                      <div key={item.id} className="upload-file-row">
                        <div style={{ minWidth: 0 }}>
                          <div style={{ fontWeight: 600, wordBreak: "break-word" }}>
                            {item.file.name}
                          </div>
                          <div className="hint">
                            {(item.file.size / 1024).toFixed(0)} KB ·{" "}
                            {item.kind === "template"
                              ? "House template (populates standard language & silent-edit fingerprint)"
                              : "Historical deal (extracts tracked edits & precedent citations)"}
                          </div>
                        </div>
                        <div className="btn-row">
                          <button
                            type="button"
                            className="pill-btn"
                            aria-pressed={item.kind === "template"}
                            onClick={() => toggleFileKind(item.id)}
                          >
                            {item.kind === "template" ? "Standard Template" : "Historical Deal"}
                          </button>
                          <button
                            type="button"
                            className="btn btn-ghost btn-sm"
                            onClick={() => removeStagedFile(item.id)}
                          >
                            Remove
                          </button>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {/* Existing Onboarded Docs */}
              {existingDocs.length > 0 && (
                <details className="disclosure">
                  <summary>
                    Previously Uploaded Onboarding Agreements ({existingDocs.length})
                  </summary>
                  <div className="form-stack" style={{ gap: "0.45rem" }}>
                    {existingDocs.map((doc) => (
                      <div key={doc.doc_id} className="upload-file-row">
                        <div>
                          <div style={{ fontWeight: 600 }}>{doc.filename}</div>
                          <div className="hint">
                            {doc.doc_kind === "template" ? "Template" : `Deal: ${doc.deal_name}`}
                            {doc.parsed_date ? ` · ${doc.parsed_date}` : ""} · {doc.clause_count}{" "}
                            clauses · {doc.tracked_changes} tracked change
                            {doc.tracked_changes === 1 ? "" : "s"} · {doc.comment_count ?? 0}{" "}
                            comment{(doc.comment_count ?? 0) === 1 ? "" : "s"}
                          </div>
                        </div>
                        <button
                          type="button"
                          className="btn btn-ghost btn-sm"
                          onClick={() => void handleDeleteExistingDoc(doc.doc_id, doc.filename)}
                        >
                          Remove
                        </button>
                      </div>
                    ))}
                  </div>
                </details>
              )}

              {/* Merge vs Replace & Optional AI Fallback Mining */}
              {existingPlaybookCount > 0 && (
                <fieldset>
                  <legend>Existing Playbook ({existingPlaybookCount} rules detected)</legend>
                  <div className="radio-group">
                    <label className="radio-option">
                      <input
                        type="radio"
                        name="playbook_mode"
                        value="merge"
                        checked={playbookMode === "merge"}
                        onChange={() => setPlaybookMode("merge")}
                      />
                      <span>Merge safely (Recommended: keeps locked rules &amp; past deals)</span>
                    </label>
                    <label className="radio-option">
                      <input
                        type="radio"
                        name="playbook_mode"
                        value="replace"
                        checked={playbookMode === "replace"}
                        onChange={() => setPlaybookMode("replace")}
                      />
                      <span>Reset to fresh 20-clause SaaS baseline</span>
                    </label>
                  </div>
                </fieldset>
              )}

              {stagedFiles.length > 0 && (
                <div
                  className="surface-card"
                  style={{ background: "var(--surface-subtle)", padding: "1rem" }}
                >
                  <label className="radio-option">
                    <input
                      type="checkbox"
                      checked={useAiMining}
                      onChange={(e) => setUseAiMining(e.target.checked)}
                    />
                    <span>
                      <strong>Deep AI Fallback Mining (Optional · uses LLM credits)</strong>: sends
                      extracted redlines and margin comments to your configured LLM provider to
                      distill conditional fallback bands and rationale. Leave unchecked for instant
                      $0 local deterministic extraction.
                    </span>
                  </label>
                </div>
              )}

              {activeJob && activeJob.status === "running" && (
                <div className="surface-card" style={{ background: "var(--surface-subtle)" }}>
                  <div
                    style={{
                      display: "flex",
                      justifyContent: "space-between",
                      marginBottom: "0.45rem",
                    }}
                  >
                    <strong>{activeJob.stage}</strong>
                    <span className="tabular">{activeJob.progress_pct ?? 10}%</span>
                  </div>
                  <div className="progress-track">
                    <div
                      className="progress-fill"
                      style={{ width: `${activeJob.progress_pct ?? 10}%` }}
                    />
                  </div>
                </div>
              )}

              <div
                style={{
                  display: "flex",
                  flexWrap: "wrap",
                  justifyContent: "space-between",
                  gap: "0.75rem",
                  paddingTop: "0.25rem",
                }}
              >
                <button
                  type="button"
                  className="btn"
                  disabled={submitting}
                  onClick={() => moveToStep(2)}
                >
                  ← Back to Profile
                </button>

                <div className="btn-row">
                  {stagedFiles.length > 0 && (
                    <button
                      type="button"
                      className="btn"
                      disabled={submitting}
                      onClick={() => void handleRunOnboarding(true)}
                    >
                      Skip Upload (Use 0 Docs)
                    </button>
                  )}
                  <button
                    type="button"
                    className="btn btn-primary"
                    disabled={submitting}
                    onClick={() => void handleRunOnboarding(false)}
                  >
                    {submitting
                      ? "Building Playbook…"
                      : stagedFiles.length === 0
                        ? "Create 20-Clause Playbook ($0 Instant)"
                        : useAiMining
                          ? `Build Playbook + AI Mine (${stagedFiles.length} file${stagedFiles.length === 1 ? "" : "s"})`
                          : `Build Playbook ($0 Instant · ${stagedFiles.length} file${stagedFiles.length === 1 ? "" : "s"})`}
                  </button>
                </div>
              </div>
            </div>
          </section>

          {/* STEP 4: Playbook Ready */}
          <section hidden={step !== 4} aria-labelledby="step4-heading" className="form-stack">
            <div className="surface-card form-stack">
              <div
                style={{
                  display: "flex",
                  flexWrap: "wrap",
                  justifyContent: "space-between",
                  alignItems: "flex-start",
                  gap: "0.75rem",
                }}
              >
                <div>
                  <h2
                    id="step4-heading"
                    ref={step4HeadingRef}
                    tabIndex={-1}
                    style={{ margin: 0, fontSize: "1.55rem" }}
                  >
                    {result?.playbook_name || "Your SaaS Living Playbook"} is Ready
                  </h2>
                  <p className="muted" style={{ margin: "0.25rem 0 0" }}>
                    Every baseline clause is parameterized with{" "}
                    {profile.company_legal_name || "your company"}
                    &apos;s legal notice email, governing law, caps, COI limits, and SLA
                    commitments.
                    {result && Number(result.stats.comments_detected ?? 0) > 0 && (
                      <>
                        {" "}
                        Detected {String(result.stats.comments_detected)} negotiation comment
                        {Number(result.stats.comments_detected) === 1 ? "" : "s"} across your
                        uploaded agreements.
                      </>
                    )}
                  </p>
                </div>
                {result && (
                  <span className="badge badge-approved">{tierBadgeLabel(result.tier)}</span>
                )}
              </div>

              {result && (
                <div className="brief-grid">
                  <div className="brief-tile">
                    <div className="brief-tile-label">Clause Policies</div>
                    <div className="brief-tile-value tabular">{result.playbook_rule_count}</div>
                  </div>
                  <div className="brief-tile">
                    <div className="brief-tile-label">Templates Fingerprinted</div>
                    <div className="brief-tile-value tabular">
                      {String(result.stats.templates_registered ?? 0)}
                    </div>
                  </div>
                  <div className="brief-tile">
                    <div className="brief-tile-label">Precedents Indexed</div>
                    <div className="brief-tile-value tabular">
                      {String(result.stats.precedent_index_count ?? 0)}
                    </div>
                  </div>
                  <div className="brief-tile">
                    <div className="brief-tile-label">Surgical Exemplars Added</div>
                    <div className="brief-tile-value tabular">
                      {String(result.stats.exemplars_added ?? 0)}
                    </div>
                  </div>
                </div>
              )}

              <div className="btn-row">
                <Link href="/" className="btn btn-primary">
                  Review Your First Contract →
                </Link>
                <Link href="/playbook" className="btn">
                  Inspect &amp; Edit Playbook
                </Link>
                <button type="button" className="btn btn-ghost" onClick={() => moveToStep(3)}>
                  Add More Agreements
                </button>
              </div>
            </div>

            {result && (
              <div className="surface-card form-stack">
                <div
                  style={{
                    display: "flex",
                    flexWrap: "wrap",
                    justifyContent: "space-between",
                    alignItems: "center",
                    gap: "0.75rem",
                  }}
                >
                  <h3 style={{ margin: 0, fontSize: "1.2rem" }}>
                    Parameterized Clause Policies ({filteredPreviewRules.length})
                  </h3>
                  <search style={{ minWidth: "240px" }}>
                    <label htmlFor={previewSearchId} className="visually-hidden">
                      Filter preview policies
                    </label>
                    <input
                      id={previewSearchId}
                      type="search"
                      placeholder="Filter clauses…"
                      value={previewSearch}
                      onChange={(e) => setPreviewSearch(e.target.value)}
                    />
                  </search>
                </div>

                <div className="form-stack" style={{ gap: "0.75rem" }}>
                  {filteredPreviewRules.map((rule) => (
                    <article key={rule.clause_id} className="clause-card">
                      <div className="clause-card-header">
                        <h4 className="clause-card-title">{rule.title}</h4>
                        <div className="btn-row">
                          <span className={`badge badge-${rule.lock_state}`}>
                            {rule.lock_state}
                          </span>
                          <span className="badge badge-neutral">
                            {rule.fallbacks_count} fallback(s) · {rule.precedents_count}{" "}
                            precedent(s)
                          </span>
                        </div>
                      </div>
                      <div>
                        <div className="note-block-label">Standard Position</div>
                        <p style={{ margin: 0, fontSize: "0.94rem" }}>{rule.preferred_position}</p>
                      </div>
                      {rule.standard_language && (
                        <div>
                          <div className="note-block-label">Baseline Clause Language</div>
                          <p
                            style={{
                              margin: 0,
                              fontSize: "0.9rem",
                              color: "var(--ink-secondary)",
                            }}
                          >
                            {rule.standard_language}
                          </p>
                        </div>
                      )}
                    </article>
                  ))}
                </div>
              </div>
            )}
          </section>
        </>
      )}
    </AppShell>
  );
}
