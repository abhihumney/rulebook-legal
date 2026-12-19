"use client";

import React, { useCallback, useEffect, useId, useState } from "react";
import { fetchLLMSettings, saveLLMSettings, testLLMSettings } from "@/lib/api";
import type {
  LLMProvider,
  LLMSettingsResponse,
  LLMSettingsUpdatePayload,
  LLMTestPayload,
  LLMTestResponse,
  ReasoningEffort,
} from "@/lib/types";

interface ProviderOption {
  value: LLMProvider;
  label: string;
  defaultModel: string;
  presets: string[];
  keyPlaceholder: string;
  keyDocsUrl?: string;
}

const PROVIDER_OPTIONS: ProviderOption[] = [
  {
    value: "openrouter",
    label: "OpenRouter (Recommended - Zero Data Retention)",
    defaultModel: "google/gemini-3.5-flash-lite",
    presets: [
      "google/gemini-3.5-flash-lite",
      "meta/muse-ember-1.1",
      "anthropic/claude-sonnet-4-6",
      "openai/gpt-6-luna",
    ],
    keyPlaceholder: "sk-or-v1-...",
    keyDocsUrl: "https://openrouter.ai/keys",
  },
  {
    value: "anthropic",
    label: "Anthropic (Direct)",
    defaultModel: "claude-sonnet-4-6",
    presets: ["claude-sonnet-4-6", "claude-3-5-haiku-latest"],
    keyPlaceholder: "sk-ant-...",
    keyDocsUrl: "https://console.anthropic.com/settings/keys",
  },
  {
    value: "openai",
    label: "OpenAI (Direct)",
    defaultModel: "gpt-6-luna",
    presets: ["gpt-6-luna", "gpt-4.1-mini", "gpt-4o"],
    keyPlaceholder: "sk-...",
    keyDocsUrl: "https://platform.openai.com/api-keys",
  },
  {
    value: "gemini",
    label: "Google Gemini (Direct)",
    defaultModel: "gemini-3.5-flash-lite",
    presets: ["gemini-3.5-flash-lite", "gemini-2.5-pro", "gemini-2.5-flash"],
    keyPlaceholder: "AIza...",
    keyDocsUrl: "https://aistudio.google.com/apikey",
  },
  {
    value: "meta",
    label: "Meta Model API (Direct)",
    defaultModel: "muse-ember-1.1",
    presets: ["muse-ember-1.1", "muse-spark-1.3"],
    keyPlaceholder: "Paste Meta Model API key",
  },
  {
    value: "ollama",
    label: "Ollama (100% Offline Local)",
    defaultModel: "llama3.1:8b",
    presets: ["llama3.1:8b", "qwen2.5:14b", "mistral-nemo"],
    keyPlaceholder: "",
  },
];

const ALL_DEFAULT_MODELS = new Set(PROVIDER_OPTIONS.map((p) => p.defaultModel));

const EFFORT_OPTIONS: Array<{ value: ReasoningEffort; label: string; hint: string }> = [
  { value: "low", label: "Low", hint: "Fastest & lowest cost" },
  { value: "medium", label: "Medium", hint: "Balanced speed and depth" },
  { value: "high", label: "High", hint: "Thorough contract reasoning" },
  { value: "max", label: "Max", hint: "Deepest (best for Muse Ember)" },
];

export interface LLMSettingsPanelProps {
  mode: "onboarding" | "settings";
  headingId?: string;
  headingRef?: React.RefObject<HTMLHeadingElement | null>;
  onConfigured?: (settings: LLMSettingsResponse) => void;
  onContinue?: () => void;
  onSkip?: () => void;
}

function getProviderMeta(provider: LLMProvider): ProviderOption {
  return PROVIDER_OPTIONS.find((p) => p.value === provider) ?? PROVIDER_OPTIONS[0];
}

export default function LLMSettingsPanel({
  mode,
  headingId,
  headingRef,
  onConfigured,
  onContinue,
  onSkip,
}: LLMSettingsPanelProps) {
  const [serverSettings, setServerSettings] = useState<LLMSettingsResponse | null>(null);
  const [provider, setProvider] = useState<LLMProvider>("openrouter");
  const [model, setModel] = useState("google/gemini-3.5-flash-lite");
  const [apiKeyInput, setApiKeyInput] = useState("");
  const [showKey, setShowKey] = useState(false);
  const [openrouterZdr, setOpenrouterZdr] = useState(true);
  const [reasoningEffort, setReasoningEffort] = useState<ReasoningEffort>("low");
  const [ollamaBaseUrl, setOllamaBaseUrl] = useState("http://host.docker.internal:11434");

  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState(false);
  const [clearingKey, setClearingKey] = useState(false);
  const [testResult, setTestResult] = useState<LLMTestResponse | null>(null);
  const [errorMsg, setErrorMsg] = useState("");
  const [statusMsg, setStatusMsg] = useState("");

  const fallbackHeadingId = useId();
  const resolvedHeadingId = headingId ?? fallbackHeadingId;
  const providerId = useId();
  const modelId = useId();
  const modelHelpId = useId();
  const apiKeyId = useId();
  const apiKeyHelpId = useId();
  const ollamaUrlId = useId();
  const ollamaHelpId = useId();
  const zdrId = useId();
  const zdrHelpId = useId();

  const applyServerSettings = useCallback((data: LLMSettingsResponse) => {
    setServerSettings(data);
    setProvider(data.provider);
    setModel(data.model);
    setOpenrouterZdr(data.openrouter_zdr);
    setReasoningEffort(data.reasoning_effort);
    setOllamaBaseUrl(data.ollama_base_url);
  }, []);

  const loadSettings = useCallback(async () => {
    setLoading(true);
    setErrorMsg("");
    try {
      const data = await fetchLLMSettings();
      applyServerSettings(data);
    } catch (err) {
      setErrorMsg(
        err instanceof Error
          ? `Could not load AI model settings (${err.message}).`
          : "Could not load AI model settings.",
      );
    } finally {
      setLoading(false);
    }
  }, [applyServerSettings]);

  useEffect(() => {
    void loadSettings();
  }, [loadSettings]);

  const meta = getProviderMeta(provider);
  const isOllama = provider === "ollama";
  const providerHint = serverSettings?.provider_key_hints?.[provider];
  const hasSavedKey = Boolean(providerHint?.has_key);

  const handleProviderChange = (next: LLMProvider) => {
    setProvider(next);
    setApiKeyInput("");
    setShowKey(false);
    setTestResult(null);
    setErrorMsg("");
    setStatusMsg("");
    const nextMeta = getProviderMeta(next);
    if (!model.trim() || ALL_DEFAULT_MODELS.has(model.trim())) {
      setModel(nextMeta.defaultModel);
    }
    if (next === "openrouter") {
      setOpenrouterZdr(true);
    }
  };

  const buildUpdatePayload = (clearApiKey = false): LLMSettingsUpdatePayload => {
    const trimmedKey = apiKeyInput.trim();
    const payload: LLMSettingsUpdatePayload = {
      provider,
      model: model.trim(),
      openrouter_zdr: openrouterZdr,
      reasoning_effort: reasoningEffort,
      ollama_base_url: ollamaBaseUrl.trim(),
    };
    if (clearApiKey) {
      payload.clear_api_key = true;
    } else if (trimmedKey && !isOllama) {
      payload.api_key = trimmedKey;
    }
    return payload;
  };

  const buildTestPayload = (): LLMTestPayload => {
    const trimmedKey = apiKeyInput.trim();
    const payload: LLMTestPayload = {
      provider,
      model: model.trim(),
      openrouter_zdr: openrouterZdr,
      reasoning_effort: reasoningEffort,
      ollama_base_url: ollamaBaseUrl.trim(),
    };
    if (trimmedKey && !isOllama) {
      payload.api_key = trimmedKey;
    }
    return payload;
  };

  const handleTestOnly = async () => {
    setErrorMsg("");
    setStatusMsg("");
    setTestResult(null);
    if (!model.trim()) {
      setErrorMsg("Enter a Model ID before testing the connection.");
      return;
    }
    setTesting(true);
    try {
      const res = await testLLMSettings(buildTestPayload());
      setTestResult(res);
      if (res.ok) {
        const saved = await saveLLMSettings(buildUpdatePayload(false));
        applyServerSettings(saved);
        setApiKeyInput("");
        setStatusMsg("Connection verified and settings saved. Ready to use immediately.");
        onConfigured?.(saved);
      } else {
        setErrorMsg(res.message);
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Connection test failed.");
    } finally {
      setTesting(false);
    }
  };

  const handleClearSavedKey = async () => {
    if (isOllama) return;
    setErrorMsg("");
    setStatusMsg("");
    setTestResult(null);
    setClearingKey(true);
    try {
      const saved = await saveLLMSettings(buildUpdatePayload(true));
      applyServerSettings(saved);
      setApiKeyInput("");
      setStatusMsg(`Cleared the UI-saved API key for ${meta.label.split(" (")[0]}.`);
      onConfigured?.(saved);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Could not clear saved API key.");
    } finally {
      setClearingKey(false);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg("");
    setStatusMsg("");
    setTestResult(null);
    if (!model.trim()) {
      setErrorMsg("Enter a Model ID before continuing.");
      return;
    }
    if (mode === "onboarding") {
      setTesting(true);
      try {
        const res = await testLLMSettings(buildTestPayload());
        setTestResult(res);
        if (!res.ok) {
          setErrorMsg(res.message);
          return;
        }
        setSaving(true);
        const saved = await saveLLMSettings(buildUpdatePayload(false));
        applyServerSettings(saved);
        setApiKeyInput("");
        setStatusMsg(res.message);
        onConfigured?.(saved);
        onContinue?.();
      } catch (err) {
        setErrorMsg(err instanceof Error ? err.message : "Could not verify or save AI settings.");
      } finally {
        setTesting(false);
        setSaving(false);
      }
      return;
    }

    setSaving(true);
    try {
      const saved = await saveLLMSettings(buildUpdatePayload(false));
      applyServerSettings(saved);
      setApiKeyInput("");
      setStatusMsg("AI model settings saved and active immediately. No restart required.");
      onConfigured?.(saved);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Could not save AI model settings.");
    } finally {
      setSaving(false);
    }
  };

  const busy = saving || testing || clearingKey;

  return (
    <form
      noValidate
      className="surface-card form-stack"
      aria-labelledby={resolvedHeadingId}
      onSubmit={(e) => void handleSubmit(e)}
    >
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
            id={resolvedHeadingId}
            ref={headingRef}
            tabIndex={mode === "onboarding" ? -1 : undefined}
            style={{ margin: 0, fontSize: "1.45rem" }}
          >
            {mode === "onboarding" ? "Step 1: Connect AI Model" : "AI Model & Privacy Settings"}
          </h2>
          <p className="muted" style={{ margin: "0.25rem 0 0" }}>
            You can use any provider or model: OpenRouter (with Zero Data Retention), Anthropic,
            OpenAI, Gemini, Meta, or 100% offline Ollama.
          </p>
        </div>
        {serverSettings && (
          <span
            className={`badge ${serverSettings.configured ? "badge-approved" : "badge-neutral"}`}
          >
            {serverSettings.configured
              ? serverSettings.provider === "ollama"
                ? "Local Ollama Ready"
                : `Connected (${serverSettings.key_hint || "Key set"})`
              : "Not Connected Yet"}
          </span>
        )}
      </div>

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
          <span>
            {statusMsg}
            {testResult && testResult.ok && testResult.latency_ms > 0
              ? ` (${testResult.latency_ms} ms)`
              : ""}
          </span>
          <button type="button" className="btn btn-sm" onClick={() => setStatusMsg("")}>
            Dismiss
          </button>
        </div>
      )}

      {loading ? (
        <p className="muted" style={{ margin: 0 }}>
          Loading AI model settings…
        </p>
      ) : (
        <>
          <div className="field">
            <label htmlFor={providerId}>AI Provider</label>
            <select
              id={providerId}
              name="provider"
              value={provider}
              onChange={(e) => handleProviderChange(e.target.value as LLMProvider)}
            >
              {PROVIDER_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>
          </div>

          <div className="field">
            <label htmlFor={modelId}>Model ID</label>
            <input
              id={modelId}
              name="model"
              type="text"
              required
              autoCorrect="off"
              autoCapitalize="none"
              spellCheck={false}
              aria-describedby={modelHelpId}
              placeholder={meta.defaultModel}
              value={model}
              onChange={(e) => {
                setModel(e.target.value);
                setTestResult(null);
              }}
            />
            <span id={modelHelpId} className="hint">
              Pick a preset below or type any model ID supported by your provider.
            </span>
            <div className="pill-group" role="group" aria-label="Recommended model presets">
              {meta.presets.map((preset) => (
                <button
                  key={preset}
                  type="button"
                  className="pill-btn"
                  aria-pressed={model.trim() === preset}
                  onClick={() => {
                    setModel(preset);
                    setTestResult(null);
                  }}
                >
                  {preset}
                </button>
              ))}
            </div>
          </div>

          {!isOllama ? (
            <div className="field">
              <label htmlFor={apiKeyId}>
                API Key
                {meta.keyDocsUrl && (
                  <>
                    {" "}
                    <a
                      href={meta.keyDocsUrl}
                      target="_blank"
                      rel="noopener noreferrer"
                      style={{ fontWeight: 400, fontSize: "0.85rem" }}
                    >
                      Get a key ↗
                    </a>
                  </>
                )}
              </label>
              <div className="btn-row" style={{ flexWrap: "nowrap" }}>
                <input
                  id={apiKeyId}
                  name="api_key"
                  type={showKey ? "text" : "password"}
                  autoComplete="off"
                  autoCorrect="off"
                  autoCapitalize="none"
                  spellCheck={false}
                  aria-describedby={apiKeyHelpId}
                  style={{ flex: 1, minWidth: 0 }}
                  placeholder={hasSavedKey ? "Leave blank to keep saved key" : meta.keyPlaceholder}
                  value={apiKeyInput}
                  onChange={(e) => {
                    setApiKeyInput(e.target.value);
                    setTestResult(null);
                  }}
                />
                <button
                  type="button"
                  className="btn btn-sm"
                  aria-pressed={showKey}
                  onClick={() => setShowKey((prev) => !prev)}
                >
                  {showKey ? "Hide" : "Show"}
                </button>
                {hasSavedKey && providerHint?.source === "ui" && (
                  <button
                    type="button"
                    className="btn btn-ghost btn-sm"
                    disabled={busy}
                    onClick={() => void handleClearSavedKey()}
                  >
                    {clearingKey ? "Clearing…" : "Clear"}
                  </button>
                )}
              </div>
              <span id={apiKeyHelpId} className="hint">
                {hasSavedKey ? (
                  <>
                    Saved key: <strong>{providerHint?.key_hint}</strong> (
                    {providerHint?.source === "ui" ? "saved in UI" : "from .env fallback"}). Leave
                    blank to keep it, or paste a new key to replace it.
                  </>
                ) : (
                  <>
                    Stored locally on your machine with strict file permissions (0600 inside{" "}
                    <code>/data</code>). Never exposed back to the browser.
                  </>
                )}
              </span>
            </div>
          ) : (
            <div className="field">
              <label htmlFor={ollamaUrlId}>Ollama Server URL</label>
              <input
                id={ollamaUrlId}
                name="ollama_base_url"
                type="url"
                required
                autoCorrect="off"
                autoCapitalize="none"
                spellCheck={false}
                aria-describedby={ollamaHelpId}
                placeholder="http://host.docker.internal:11434"
                value={ollamaBaseUrl}
                onChange={(e) => {
                  setOllamaBaseUrl(e.target.value);
                  setTestResult(null);
                }}
              />
              <span id={ollamaHelpId} className="hint">
                No API key needed. In Docker use <code>http://host.docker.internal:11434</code>;
                outside Docker use <code>http://localhost:11434</code>.
              </span>
              <div className="pill-group" role="group" aria-label="Ollama server URL presets">
                <button
                  type="button"
                  className="pill-btn"
                  aria-pressed={ollamaBaseUrl.trim() === "http://host.docker.internal:11434"}
                  onClick={() => setOllamaBaseUrl("http://host.docker.internal:11434")}
                >
                  Docker (host.docker.internal:11434)
                </button>
                <button
                  type="button"
                  className="pill-btn"
                  aria-pressed={ollamaBaseUrl.trim() === "http://localhost:11434"}
                  onClick={() => setOllamaBaseUrl("http://localhost:11434")}
                >
                  Local (localhost:11434)
                </button>
              </div>
            </div>
          )}

          {provider === "openrouter" && (
            <div
              className="surface-card"
              style={{ background: "var(--surface-subtle)", padding: "0.95rem 1.1rem" }}
            >
              <label className="radio-option" htmlFor={zdrId} style={{ alignItems: "flex-start" }}>
                <input
                  id={zdrId}
                  name="openrouter_zdr"
                  type="checkbox"
                  checked={openrouterZdr}
                  aria-describedby={zdrHelpId}
                  onChange={(e) => {
                    setOpenrouterZdr(e.target.checked);
                    setTestResult(null);
                  }}
                />
                <span>
                  <strong>Zero Data Retention (ZDR)</strong>
                  <br />
                  <span id={zdrHelpId} className="hint">
                    Routes contract clauses only to OpenRouter providers that commit not to log or
                    train on your prompts.
                  </span>
                </span>
              </label>
            </div>
          )}

          <fieldset>
            <legend>Reasoning Effort</legend>
            <div className="radio-group">
              {EFFORT_OPTIONS.map((opt) => (
                <label key={opt.value} className="radio-option">
                  <input
                    type="radio"
                    name="reasoning_effort"
                    value={opt.value}
                    checked={reasoningEffort === opt.value}
                    onChange={() => setReasoningEffort(opt.value)}
                  />
                  <span>
                    <strong>{opt.label}</strong>{" "}
                    <span className="hint" style={{ fontSize: "0.82rem" }}>
                      ({opt.hint})
                    </span>
                  </span>
                </label>
              ))}
            </div>
          </fieldset>

          {serverSettings && (
            <p className="hint" style={{ margin: 0 }}>
              Active source:{" "}
              <strong>
                {serverSettings.source === "ui"
                  ? "Saved in Web UI (overrides .env; changes take effect immediately)"
                  : "Environment / .env fallback (saving here overrides .env immediately)"}
              </strong>
              .
            </p>
          )}

          <div
            style={{
              display: "flex",
              flexWrap: "wrap",
              justifyContent: "space-between",
              alignItems: "center",
              gap: "0.75rem",
              paddingTop: "0.25rem",
            }}
          >
            {mode === "onboarding" ? (
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                disabled={busy}
                onClick={() => onSkip?.()}
              >
                Skip for now (configure later)
              </button>
            ) : (
              <button
                type="button"
                className="btn"
                disabled={busy}
                onClick={() => void handleTestOnly()}
              >
                {testing ? "Testing Connection…" : "Test Connection"}
              </button>
            )}

            <div className="btn-row">
              {mode === "onboarding" && (
                <button
                  type="button"
                  className="btn"
                  disabled={busy}
                  onClick={() => void handleTestOnly()}
                >
                  {testing && !saving ? "Testing…" : "Test Connection"}
                </button>
              )}
              <button type="submit" className="btn btn-primary" disabled={busy}>
                {mode === "onboarding"
                  ? testing || saving
                    ? "Testing & Saving…"
                    : "Test Connection & Continue"
                  : saving
                    ? "Saving…"
                    : "Save AI Settings"}
              </button>
            </div>
          </div>
        </>
      )}
    </form>
  );
}
