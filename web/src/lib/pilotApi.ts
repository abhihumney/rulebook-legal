import { ApiError } from "./api";
import type { PilotExportResponse, PilotStateResponse, PilotWorkspace } from "./pilotTypes";

async function pilotRequest<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    ...init,
    cache: "no-store",
  });
  const text = await res.text();
  let data: Record<string, unknown> = {};
  if (text) {
    try {
      data = JSON.parse(text) as Record<string, unknown>;
    } catch {
      data = { detail: text };
    }
  }
  if (!res.ok) {
    const detail = typeof data.detail === "string" ? data.detail : `Request failed (${res.status})`;
    throw new ApiError(res.status, detail, data);
  }
  return data as unknown as T;
}

export function fetchPilotState(): Promise<PilotStateResponse> {
  return pilotRequest<PilotStateResponse>("/api/pilot");
}

export function savePilotWorkspace(
  workspace: PilotWorkspace,
  expectedRevision?: string,
): Promise<{ revision: string; updated_at: string; workspace: PilotWorkspace }> {
  return pilotRequest("/api/pilot", {
    method: "PUT",
    headers: {
      "Content-Type": "application/json",
      ...(expectedRevision ? { "If-Match": `"${expectedRevision}"` } : {}),
    },
    body: JSON.stringify({
      ...workspace,
      ...(expectedRevision ? { expected_revision: expectedRevision } : {}),
    }),
  });
}

export function resetPilotWorkspace(): Promise<{ deleted: boolean }> {
  return pilotRequest("/api/pilot", {
    method: "DELETE",
  });
}

export function exportPilotScorecard(): Promise<PilotExportResponse> {
  return pilotRequest<PilotExportResponse>("/api/pilot/export", {
    method: "POST",
  });
}
