"use client";

import Link from "next/link";
import React, { useCallback, useEffect, useId, useMemo, useRef, useState } from "react";
import AppShell from "@/components/AppShell";
import LLMSettingsPanel from "@/components/LLMSettingsPanel";
import {
  createPlaybookRule,
  deletePlaybookRule,
  deleteTemplate,
  fetchPlaybook,
  fetchTemplates,
  setRuleLockState,
  updatePlaybookRule,
  uploadTemplate,
} from "@/lib/api";
import { humanizeTopic } from "@/lib/format";
import type { FallbackBand, Playbook, PlaybookRule, TemplateSummary } from "@/lib/types";

type PlaybookTab = "policies" | "templates" | "ai-model";

export default function PlaybookHandbookPage() {
  const [activeTab, setActiveTab] = useState<PlaybookTab>("policies");
  const [playbook, setPlaybook] = useState<Playbook | null>(null);
  const [templates, setTemplates] = useState<TemplateSummary[]>([]);
  const [selectedId, setSelectedId] = useState<string>("");
  const [draftRule, setDraftRule] = useState<PlaybookRule | null>(null);
  const [searchQuery, setSearchQuery] = useState("");
  const [newRedLine, setNewRedLine] = useState("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [refreshTick, setRefreshTick] = useState(0);
  const [errorMsg, setErrorMsg] = useState("");
  const [statusMsg, setStatusMsg] = useState("");

  // New Policy dialog state
  const [newRuleTitle, setNewRuleTitle] = useState("");
  const [newRulePreferred, setNewRulePreferred] = useState("");
  const addDialogRef = useRef<HTMLDialogElement>(null);
  const deleteDialogRef = useRef<HTMLDialogElement>(null);

  // Template upload form state
  const [tplFile, setTplFile] = useState<File | null>(null);
  const [tplName, setTplName] = useState("");
  const [tplType, setTplType] = useState("B2B SaaS Agreement");
  const [uploadingTpl, setUploadingTpl] = useState(false);

  const searchInputId = useId();
  const titleId = useId();
  const preferredId = useId();
  const favorableId = useId();
  const standardId = useId();
  const addRedLineId = useId();
  const addTitleId = useId();
  const deleteTitleId = useId();
  const newTitleInputId = useId();
  const newPrefInputId = useId();
  const tplFileId = useId();
  const tplNameId = useId();
  const tplTypeId = useId();

  const loadAll = useCallback(async (keepClauseId?: string) => {
    setLoading(true);
    try {
      const [pb, tpls] = await Promise.all([fetchPlaybook(), fetchTemplates()]);
      setPlaybook(pb);
      setTemplates(tpls);
      const targetId =
        keepClauseId && pb.rules.some((r) => r.clause_id === keepClauseId)
          ? keepClauseId
          : pb.rules[0]?.clause_id || "";
      setSelectedId(targetId);
      const found = pb.rules.find((r) => r.clause_id === targetId) ?? null;
      setDraftRule(found ? structuredClone(found) : null);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Could not load your Playbook.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  useEffect(() => {
    if (typeof window === "undefined") return;
    const requested = new URLSearchParams(window.location.search).get("tab");
    if (requested === "ai-model" || requested === "templates" || requested === "policies") {
      setActiveTab(requested);
    }
  }, []);

  const savedRule = useMemo(
    () => playbook?.rules.find((r) => r.clause_id === selectedId) ?? null,
    [playbook, selectedId],
  );

  const isDirty = useMemo(() => {
    if (!draftRule || !savedRule) return false;
    return JSON.stringify(draftRule) !== JSON.stringify(savedRule);
  }, [draftRule, savedRule]);

  const handleSelectRule = (rule: PlaybookRule) => {
    setSelectedId(rule.clause_id);
    setDraftRule(structuredClone(rule));
    setNewRedLine("");
    setErrorMsg("");
    setStatusMsg("");
  };

  const handleLockChange = async (nextState: "draft" | "approved" | "locked") => {
    if (!draftRule) return;
    setSaving(true);
    setErrorMsg("");
    try {
      const updated = await setRuleLockState(draftRule.clause_id, nextState, playbook?.revision);
      setDraftRule((prev) => (prev ? { ...prev, lock_state: updated.lock_state } : prev));
      setPlaybook((prev) =>
        prev
          ? {
              ...prev,
              revision: updated.playbook_revision ?? prev.revision,
              rules: prev.rules.map((r) =>
                r.clause_id === updated.clause_id ? { ...r, lock_state: updated.lock_state } : r,
              ),
            }
          : prev,
      );
      setRefreshTick((t) => t + 1);
      setStatusMsg(`Policy "${updated.title}" marked as ${nextState}.`);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Could not change lock status.");
    } finally {
      setSaving(false);
    }
  };

  const handleSaveRule = async (e?: React.FormEvent) => {
    e?.preventDefault();
    if (!draftRule) return;
    setSaving(true);
    setErrorMsg("");
    setStatusMsg("");
    try {
      const updated = await updatePlaybookRule(draftRule.clause_id, draftRule, playbook?.revision);
      const { playbook_revision: nextRevision, ...updatedRule } = updated;
      setDraftRule(structuredClone(updatedRule));
      setPlaybook((prev) =>
        prev
          ? {
              ...prev,
              revision: nextRevision ?? prev.revision,
              rules: prev.rules.map((r) => (r.clause_id === updated.clause_id ? updatedRule : r)),
            }
          : prev,
      );
      setRefreshTick((t) => t + 1);
      setStatusMsg(`Saved updates to "${updated.title}".`);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Could not save policy changes.");
    } finally {
      setSaving(false);
    }
  };

  const updateFallbackBand = (idx: number, field: keyof FallbackBand, value: string) => {
    if (!draftRule) return;
    setDraftRule({
      ...draftRule,
      acceptable_range: draftRule.acceptable_range.map((b, i) =>
        i === idx ? { ...b, [field]: value } : b,
      ),
    });
  };

  const addFallbackBand = () => {
    if (!draftRule) return;
    setDraftRule({
      ...draftRule,
      acceptable_range: [
        ...draftRule.acceptable_range,
        { condition: "Enterprise deal ($100k+)", position: "", max_limit: "" },
      ],
    });
  };

  const removeFallbackBand = (idx: number) => {
    if (!draftRule) return;
    setDraftRule({
      ...draftRule,
      acceptable_range: draftRule.acceptable_range.filter((_, i) => i !== idx),
    });
  };

  const handleAddRedLine = () => {
    if (!draftRule || !newRedLine.trim()) return;
    const item = newRedLine.trim();
    if (!draftRule.walk_away_red_lines.includes(item)) {
      setDraftRule({
        ...draftRule,
        walk_away_red_lines: [...draftRule.walk_away_red_lines, item],
      });
    }
    setNewRedLine("");
  };

  const handleRemoveRedLine = (idx: number) => {
    if (!draftRule) return;
    setDraftRule({
      ...draftRule,
      walk_away_red_lines: draftRule.walk_away_red_lines.filter((_, i) => i !== idx),
    });
  };

  const handleAddPolicySubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const cleanTitle = newRuleTitle.trim();
    const slug = cleanTitle
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "_")
      .replace(/^_+|_+$/g, "");
    if (!slug || !newRulePreferred.trim()) {
      setErrorMsg("Policy title and standard position are required.");
      return;
    }
    setSaving(true);
    setErrorMsg("");
    try {
      await createPlaybookRule(
        {
          clause_id: slug,
          title: cleanTitle,
          our_role: playbook?.our_role || "vendor",
          lock_state: "draft",
          favorable_direction: "",
          preferred_position: newRulePreferred.trim(),
          standard_language: "",
          acceptable_range: [],
          walk_away_red_lines: [],
          surgical_exemplars: [],
          precedents: [],
        },
        playbook?.revision,
      );
      if (addDialogRef.current) {
        addDialogRef.current.returnValue = "";
        addDialogRef.current.close();
      }
      setNewRuleTitle("");
      setNewRulePreferred("");
      setRefreshTick((t) => t + 1);
      await loadAll(slug);
      setStatusMsg(`Added policy "${cleanTitle}" to your Playbook.`);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Could not add policy.");
    } finally {
      setSaving(false);
    }
  };

  const handleDeleteRule = async () => {
    if (!draftRule) return;
    setSaving(true);
    setErrorMsg("");
    try {
      await deletePlaybookRule(draftRule.clause_id, false, playbook?.revision);
      if (deleteDialogRef.current) {
        deleteDialogRef.current.returnValue = "";
        deleteDialogRef.current.close();
      }
      setRefreshTick((t) => t + 1);
      setStatusMsg(`Removed "${draftRule.title}" from your Playbook.`);
      await loadAll();
    } catch (err) {
      deleteDialogRef.current?.close();
      setErrorMsg(err instanceof Error ? err.message : "Could not delete policy.");
    } finally {
      setSaving(false);
    }
  };

  const handleUploadTemplate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!tplFile) {
      setErrorMsg("Choose a .docx or .pdf template file first.");
      return;
    }
    setUploadingTpl(true);
    setErrorMsg("");
    try {
      const fd = new FormData();
      fd.append("file", tplFile);
      if (tplName.trim()) fd.append("name", tplName.trim());
      fd.append("our_role", playbook?.our_role || "vendor");
      fd.append("agreement_type", tplType.trim() || "B2B SaaS Agreement");
      const created = await uploadTemplate(fd, playbook?.revision);
      setTplFile(null);
      setTplName("");
      setRefreshTick((t) => t + 1);
      await loadAll(selectedId);
      setStatusMsg(
        `Added template "${created.name}" (${created.clause_count} clauses recognized).`,
      );
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Template upload failed.");
    } finally {
      setUploadingTpl(false);
    }
  };

  const handleDeleteTemplate = async (templateId: string, name: string) => {
    setErrorMsg("");
    try {
      await deleteTemplate(templateId);
      setRefreshTick((t) => t + 1);
      await loadAll(selectedId);
      setStatusMsg(`Removed template "${name}" and deleted its stored file.`);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Could not remove template.");
    }
  };

  const filteredRules = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return (playbook?.rules || []).filter((r) => {
      if (!q) return true;
      return (
        r.title.toLowerCase().includes(q) ||
        humanizeTopic(r.clause_id).toLowerCase().includes(q) ||
        r.preferred_position.toLowerCase().includes(q)
      );
    });
  }, [playbook, searchQuery]);

  const isLocked = draftRule?.lock_state === "locked";

  return (
    <AppShell refreshTrigger={refreshTick}>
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

      {/* Top Editorial Header & Segmented View Tabs */}
      <div
        style={{
          display: "flex",
          flexWrap: "wrap",
          alignItems: "flex-end",
          justifyContent: "space-between",
          gap: "1rem",
        }}
      >
        <div>
          <h1 style={{ margin: 0, fontSize: "1.9rem" }}>{playbook?.name || "Living Playbook"}</h1>
          <p className="muted" style={{ margin: "0.25rem 0 0" }}>
            Your team&apos;s commercial negotiation rules, fallback bands, and standard templates.
          </p>
        </div>

        <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: "0.85rem" }}>
          <Link href="/onboarding" className="btn btn-sm">
            Company Profile &amp; Setup
          </Link>
          <div className="tablist" role="tablist" aria-label="Playbook sections">
            <button
              type="button"
              role="tab"
              id="pb-tab-policies"
              className="tab-btn"
              aria-selected={activeTab === "policies"}
              onClick={() => setActiveTab("policies")}
            >
              Clause Policies ({playbook?.rules.length ?? 0})
            </button>
            <button
              type="button"
              role="tab"
              id="pb-tab-templates"
              className="tab-btn"
              aria-selected={activeTab === "templates"}
              onClick={() => setActiveTab("templates")}
            >
              Standard Templates ({templates.length})
            </button>
            <button
              type="button"
              role="tab"
              id="pb-tab-ai-model"
              className="tab-btn"
              aria-selected={activeTab === "ai-model"}
              onClick={() => setActiveTab("ai-model")}
            >
              AI Model
            </button>
          </div>
        </div>
      </div>

      {/* Tab 1: Clause Policies */}
      <div role="tabpanel" aria-labelledby="pb-tab-policies" hidden={activeTab !== "policies"}>
        {loading ? (
          <div className="surface-card">
            <p className="muted" style={{ margin: 0 }}>
              Loading Playbook policies…
            </p>
          </div>
        ) : (
          <div className="workspace-shell">
            {/* Left Sidebar: Clauses */}
            <aside className="rail-panel" aria-label="Clause policies">
              <button
                type="button"
                className="btn btn-primary"
                style={{ width: "100%" }}
                onClick={() => addDialogRef.current?.showModal()}
              >
                + Add Policy
              </button>

              <search>
                <div className="field">
                  <label htmlFor={searchInputId} style={{ fontSize: "0.82rem" }}>
                    Find a clause
                  </label>
                  <input
                    id={searchInputId}
                    type="search"
                    placeholder="e.g. Liability, Payment…"
                    value={searchQuery}
                    onChange={(e) => setSearchQuery(e.target.value)}
                  />
                </div>
              </search>

              <div className="rail-list">
                {filteredRules.map((rule) => (
                  <button
                    key={rule.clause_id}
                    type="button"
                    className="rail-item"
                    aria-current={selectedId === rule.clause_id ? "true" : undefined}
                    onClick={() => handleSelectRule(rule)}
                  >
                    <div className="rail-item-top">
                      <span className="rail-item-title">{rule.title}</span>
                      <span className={`badge badge-${rule.lock_state}`}>{rule.lock_state}</span>
                    </div>
                    <span className="rail-item-meta">
                      {rule.acceptable_range.length} fallback(s) · {rule.precedents.length}{" "}
                      precedent(s)
                    </span>
                  </button>
                ))}
              </div>
            </aside>

            {/* Right Editorial Policy Sheet */}
            <div>
              {!draftRule ? (
                <div className="surface-card">
                  <p className="muted" style={{ margin: 0 }}>
                    Select a clause policy on the left or click &ldquo;+ Add Policy&rdquo;.
                  </p>
                </div>
              ) : (
                <form className="form-stack" onSubmit={(e) => void handleSaveRule(e)}>
                  <section className="surface-card form-stack">
                    <div
                      style={{
                        display: "flex",
                        flexWrap: "wrap",
                        alignItems: "center",
                        justifyContent: "space-between",
                        gap: "0.75rem",
                      }}
                    >
                      <h2 style={{ margin: 0, fontSize: "1.6rem" }}>{draftRule.title}</h2>
                      <button
                        type="button"
                        className="btn btn-ghost btn-sm"
                        disabled={isLocked || saving}
                        onClick={() => deleteDialogRef.current?.showModal()}
                      >
                        Remove Policy
                      </button>
                    </div>

                    {isLocked && (
                      <div className="banner banner-warning">
                        <span>
                          <strong>This policy is locked.</strong> Switch it to Approved or Draft
                          below to make edits or accept AI updates.
                        </span>
                      </div>
                    )}

                    <fieldset>
                      <legend>Approval Status</legend>
                      <div className="radio-group">
                        {(
                          [
                            ["draft", "Draft"],
                            ["approved", "Approved"],
                            ["locked", "Locked (Protected)"],
                          ] as const
                        ).map(([state, label]) => (
                          <label key={state} className="radio-option">
                            <input
                              type="radio"
                              name="lock_state"
                              value={state}
                              checked={draftRule.lock_state === state}
                              disabled={saving}
                              onChange={() => void handleLockChange(state)}
                            />
                            <span>{label}</span>
                          </label>
                        ))}
                      </div>
                    </fieldset>

                    <div className="field">
                      <label htmlFor={titleId}>Policy Name</label>
                      <input
                        id={titleId}
                        type="text"
                        required
                        disabled={isLocked}
                        value={draftRule.title}
                        onChange={(e) => setDraftRule({ ...draftRule, title: e.target.value })}
                      />
                    </div>

                    <div className="field">
                      <label htmlFor={preferredId}>Our Standard Position</label>
                      <textarea
                        id={preferredId}
                        required
                        disabled={isLocked}
                        value={draftRule.preferred_position}
                        onChange={(e) =>
                          setDraftRule({ ...draftRule, preferred_position: e.target.value })
                        }
                      />
                    </div>

                    <div className="field">
                      <label htmlFor={favorableId}>When to Leave Untouched (Favorable to Us)</label>
                      <textarea
                        id={favorableId}
                        disabled={isLocked}
                        placeholder="Describe wording from a counterparty that is already better than our standard…"
                        value={draftRule.favorable_direction}
                        onChange={(e) =>
                          setDraftRule({ ...draftRule, favorable_direction: e.target.value })
                        }
                      />
                    </div>

                    {/* Approved Fallbacks */}
                    <div>
                      <div
                        style={{
                          display: "flex",
                          alignItems: "center",
                          justifyContent: "space-between",
                          marginBottom: "0.5rem",
                        }}
                      >
                        <strong style={{ fontSize: "0.94rem" }}>
                          Approved Fallbacks ({draftRule.acceptable_range.length})
                        </strong>
                        <button
                          type="button"
                          className="btn btn-sm"
                          disabled={isLocked}
                          onClick={addFallbackBand}
                        >
                          + Add Fallback
                        </button>
                      </div>

                      {draftRule.acceptable_range.length === 0 ? (
                        <p className="hint" style={{ margin: 0 }}>
                          No fallback concessions defined yet - Rulebook will push back to your
                          standard position.
                        </p>
                      ) : (
                        <div className="form-stack" style={{ gap: "0.65rem" }}>
                          {draftRule.acceptable_range.map((band, idx) => (
                            <div
                              key={idx}
                              style={{
                                border: "1px solid var(--border)",
                                borderRadius: "var(--radius-sm)",
                                background: "var(--surface-subtle)",
                                padding: "0.85rem",
                                display: "grid",
                                gap: "0.6rem",
                              }}
                            >
                              <div
                                style={{
                                  display: "grid",
                                  gridTemplateColumns: "repeat(auto-fit, minmax(190px, 1fr))",
                                  gap: "0.6rem",
                                }}
                              >
                                <div className="field">
                                  <label htmlFor={`band-cond-${idx}`}>When Allowed</label>
                                  <input
                                    id={`band-cond-${idx}`}
                                    type="text"
                                    disabled={isLocked}
                                    value={band.condition}
                                    onChange={(e) =>
                                      updateFallbackBand(idx, "condition", e.target.value)
                                    }
                                  />
                                </div>
                                <div className="field">
                                  <label htmlFor={`band-max-${idx}`}>Hard Limit</label>
                                  <input
                                    id={`band-max-${idx}`}
                                    type="text"
                                    disabled={isLocked}
                                    value={band.max_limit}
                                    onChange={(e) =>
                                      updateFallbackBand(idx, "max_limit", e.target.value)
                                    }
                                  />
                                </div>
                              </div>
                              <div className="field">
                                <label htmlFor={`band-pos-${idx}`}>Acceptable Wording</label>
                                <input
                                  id={`band-pos-${idx}`}
                                  type="text"
                                  disabled={isLocked}
                                  value={band.position}
                                  onChange={(e) =>
                                    updateFallbackBand(idx, "position", e.target.value)
                                  }
                                />
                              </div>
                              <div>
                                <button
                                  type="button"
                                  className="btn btn-ghost btn-sm"
                                  disabled={isLocked}
                                  onClick={() => removeFallbackBand(idx)}
                                >
                                  Remove fallback
                                </button>
                              </div>
                            </div>
                          ))}
                        </div>
                      )}
                    </div>

                    {/* Walk-Away Red Lines as Chips */}
                    <div className="field">
                      <label htmlFor={addRedLineId}>Never Accept (Walk-Away Red Lines)</label>
                      {draftRule.walk_away_red_lines.length > 0 && (
                        <div className="chip-list" style={{ marginBottom: "0.35rem" }}>
                          {draftRule.walk_away_red_lines.map((line, idx) => (
                            <span key={idx} className="chip-danger">
                              <span>{line}</span>
                              {!isLocked && (
                                <button
                                  type="button"
                                  className="chip-remove"
                                  aria-label={`Remove red line: ${line}`}
                                  onClick={() => handleRemoveRedLine(idx)}
                                >
                                  ×
                                </button>
                              )}
                            </span>
                          ))}
                        </div>
                      )}
                      {!isLocked && (
                        <div className="btn-row">
                          <input
                            id={addRedLineId}
                            type="text"
                            style={{ flex: 1, minWidth: "220px" }}
                            placeholder="Add a deal-breaker term (e.g. Uncapped general liability)…"
                            value={newRedLine}
                            onChange={(e) => setNewRedLine(e.target.value)}
                            onKeyDown={(e) => {
                              if (e.key === "Enter") {
                                e.preventDefault();
                                handleAddRedLine();
                              }
                            }}
                          />
                          <button type="button" className="btn btn-sm" onClick={handleAddRedLine}>
                            Add
                          </button>
                        </div>
                      )}
                    </div>

                    {/* Secondary Template Language tucked cleanly inside <details> */}
                    <details className="disclosure">
                      <summary>Standard Template Clause Text (optional fallback wording)</summary>
                      <div className="field">
                        <label htmlFor={standardId}>Exact Template Language</label>
                        <textarea
                          id={standardId}
                          disabled={isLocked}
                          value={draftRule.standard_language}
                          onChange={(e) =>
                            setDraftRule({ ...draftRule, standard_language: e.target.value })
                          }
                        />
                      </div>
                    </details>

                    {/* Signed Precedents */}
                    {draftRule.precedents.length > 0 && (
                      <div style={{ paddingTop: "0.75rem", borderTop: "1px solid var(--border)" }}>
                        <strong style={{ fontSize: "0.94rem" }}>
                          Signed Past Deals ({draftRule.precedents.length})
                        </strong>
                        <ul style={{ margin: "0.5rem 0 0", paddingInlineStart: "1.2rem" }}>
                          {draftRule.precedents.map((p, idx) => (
                            <li key={`${p.deal_id}-${idx}`} style={{ marginBottom: "0.45rem" }}>
                              {p.source_file.startsWith("http") ? (
                                <a
                                  href={p.source_file}
                                  target="_blank"
                                  rel="noopener noreferrer"
                                  className="precedent-chip"
                                  style={{ marginRight: "0.4rem" }}
                                >
                                  {p.deal_id} ↗
                                </a>
                              ) : (
                                <strong style={{ marginRight: "0.35rem" }}>{p.deal_id}</strong>
                              )}
                              {p.date ? <span className="muted">({p.date}) </span> : null}
                              <span>{p.summary || p.quote.slice(0, 140)}</span>
                            </li>
                          ))}
                        </ul>
                      </div>
                    )}
                  </section>

                  {/* Sticky Unsaved Changes Bar */}
                  {isDirty && !isLocked && (
                    <div className="sticky-save-bar" role="status" aria-live="polite">
                      <span>You have unsaved changes to &ldquo;{draftRule.title}&rdquo;.</span>
                      <div className="btn-row">
                        <button
                          type="button"
                          className="btn btn-sm"
                          onClick={() => savedRule && setDraftRule(structuredClone(savedRule))}
                        >
                          Discard
                        </button>
                        <button type="submit" className="btn btn-primary btn-sm" disabled={saving}>
                          {saving ? "Saving…" : "Save Policy"}
                        </button>
                      </div>
                    </div>
                  )}
                </form>
              )}
            </div>
          </div>
        )}
      </div>

      {/* Tab 2: Standard Templates */}
      <div role="tabpanel" aria-labelledby="pb-tab-templates" hidden={activeTab !== "templates"}>
        <div className="form-stack">
          <section className="surface-card">
            <h2 style={{ margin: "0 0 0.3rem", fontSize: "1.35rem" }}>
              Onboard your standard agreement template
            </h2>
            <p className="muted" style={{ margin: "0 0 1rem" }}>
              Upload your company&apos;s own template (.docx or .pdf). Rulebook uses it to
              automatically recognize when a contract is &ldquo;Our Paper&rdquo; (even if a customer
              turned Track Changes off) and populates baseline clause wording ($0).
            </p>

            <form className="form-stack" onSubmit={(e) => void handleUploadTemplate(e)}>
              <div
                style={{
                  display: "grid",
                  gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))",
                  gap: "0.85rem",
                }}
              >
                <div className="field">
                  <label htmlFor={tplFileId}>Template file (.docx or .pdf)</label>
                  <input
                    id={tplFileId}
                    type="file"
                    accept=".docx,.pdf"
                    onChange={(e) => setTplFile(e.target.files?.[0] ?? null)}
                  />
                </div>
                <div className="field">
                  <label htmlFor={tplNameId}>Display Name (optional)</label>
                  <input
                    id={tplNameId}
                    type="text"
                    placeholder="e.g. Standard SaaS MSA"
                    value={tplName}
                    onChange={(e) => setTplName(e.target.value)}
                  />
                </div>
                <div className="field">
                  <label htmlFor={tplTypeId}>Agreement Type</label>
                  <input
                    id={tplTypeId}
                    type="text"
                    value={tplType}
                    onChange={(e) => setTplType(e.target.value)}
                  />
                </div>
              </div>
              <div>
                <button
                  type="submit"
                  className="btn btn-primary"
                  disabled={uploadingTpl || !tplFile}
                >
                  {uploadingTpl ? "Onboarding…" : "Onboard Template ($0)"}
                </button>
              </div>
            </form>
          </section>

          {templates.length === 0 ? (
            <div className="surface-card">
              <p className="muted" style={{ margin: 0 }}>
                No standard templates onboarded yet.
              </p>
            </div>
          ) : (
            templates.map((t) => (
              <article key={t.template_id} className="clause-card">
                <div className="clause-card-header">
                  <div>
                    <h3 className="clause-card-title">{t.name}</h3>
                    <span className="hint">
                      {t.agreement_type} · {t.clause_count} substantive clauses recognized
                    </span>
                  </div>
                  <button
                    type="button"
                    className="btn btn-ghost btn-sm"
                    onClick={() => void handleDeleteTemplate(t.template_id, t.name)}
                  >
                    Remove
                  </button>
                </div>
              </article>
            ))
          )}
        </div>
      </div>

      {/* Tab 3: AI Model */}
      <div role="tabpanel" aria-labelledby="pb-tab-ai-model" hidden={activeTab !== "ai-model"}>
        <div style={{ maxWidth: "760px" }}>
          <LLMSettingsPanel mode="settings" onConfigured={() => setRefreshTick((t) => t + 1)} />
        </div>
      </div>

      {/* Add Policy Dialog */}
      <dialog ref={addDialogRef} aria-labelledby={addTitleId}>
        <h1 id={addTitleId}>Add Clause Policy</h1>
        <form className="form-stack" onSubmit={(e) => void handleAddPolicySubmit(e)}>
          <div className="field">
            <label htmlFor={newTitleInputId}>Policy Title</label>
            <input
              id={newTitleInputId}
              type="text"
              required
              placeholder="e.g. Insurance Coverage"
              value={newRuleTitle}
              onChange={(e) => setNewRuleTitle(e.target.value)}
            />
          </div>
          <div className="field">
            <label htmlFor={newPrefInputId}>Our Standard Position</label>
            <textarea
              id={newPrefInputId}
              required
              placeholder="Describe your company's ideal starting position…"
              value={newRulePreferred}
              onChange={(e) => setNewRulePreferred(e.target.value)}
            />
          </div>
          <div className="btn-row" style={{ justifyContent: "flex-end" }}>
            <button
              type="button"
              className="btn"
              onClick={() => {
                if (addDialogRef.current) {
                  addDialogRef.current.returnValue = "";
                  addDialogRef.current.close();
                }
              }}
            >
              Cancel
            </button>
            <button type="submit" className="btn btn-primary" disabled={saving}>
              {saving ? "Adding…" : "Add Policy"}
            </button>
          </div>
        </form>
      </dialog>

      {/* Delete Policy Dialog */}
      <dialog ref={deleteDialogRef} aria-labelledby={deleteTitleId}>
        <h1 id={deleteTitleId}>Remove this policy?</h1>
        <p>
          Remove <strong>{draftRule?.title}</strong> from your Living Playbook?
        </p>
        <div className="btn-row" style={{ justifyContent: "flex-end" }}>
          <button
            type="button"
            className="btn"
            autoFocus
            onClick={() => {
              if (deleteDialogRef.current) {
                deleteDialogRef.current.returnValue = "";
                deleteDialogRef.current.close();
              }
            }}
          >
            Cancel
          </button>
          <button
            type="button"
            className="btn btn-danger"
            disabled={saving}
            onClick={() => void handleDeleteRule()}
          >
            Remove Policy
          </button>
        </div>
      </dialog>
    </AppShell>
  );
}
