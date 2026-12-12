import type { Message, Category, Candidate, HardRule, SpamRow } from "./types";
export interface SessionUser { id: string; name: string; email: string; role: "reader" | "agent" | "senior" | "admin"; organization?: string }
export interface ChannelAccount {
  id: string; channel: string; name: string; external_id: string; enabled: boolean;
  logo: string; color: string; status: string; tone: string; detail: string;
  metas: { k: string; v: string }[];
  approved_templates?: { name: string; language: string; text: string; components: unknown[] }[];
}
export interface Stats {
  kpis: { label: string; to: number; unit: string; note: string }[];
  channels: { name: string; color: string; value: number }[];
  days: { d: string; v: number }[];
  riskDist: { level: string; pct: number }[];
  quality: { cat: string; p: number; r: number; f: number; bold?: boolean }[];
  delays: { level: string; median: string; target: string; met: number }[];
  suggestion: { id?: string; count: number; topic: string };
}
export interface ReclassRow { id: string; from: string; excerpt: string; old: string; score: number; verdict: string | null; why: string }
export interface RemoteJob {
  id: string; status: string; total: number; processed: number; progress: number;
  category: string; error: string | null; conflicts: number; rollback_conflicts: number;
  counts: { sure: number; check: number; rejected: number };
  tabs: { sure: ReclassRow[]; check: ReclassRow[]; rejected: ReclassRow[] };
}
export interface SpamData {
  counters: { blocked: number; suspects: number; fp: string; quarantine: number; rail: number };
  lists: Record<string, SpamRow[]>; blocklist: string[]; allowlist: string[];
  settings: { links: boolean; neutralize: boolean; quarantineExec: boolean };
}
export interface Bootstrap {
  eventCursor: number;
  pendingTotal?: number;
  user: SessionUser; messages: Message[]; categories: Category[]; candidates: Candidate[];
  stats: Stats; spam?: SpamData; hardRules: HardRule[]; channels: ChannelAccount[];
  team: { id: string; user_id: string; name: string; email: string; role: string; can: string; active: boolean }[];
  riskPolicies: { level: string; validation: string; auto: string; delay: string; alerts: string }[];
  riskStats: { distribution: { level: string; pct: number }[]; quality: { k: string; v: string }[] };
  jobs?: RemoteJob[];
}
export class ApiError extends Error {
  constructor(message: string, public status: number) { super(message); }
}
const ROOT = "/api/v1";
function csrf(): string {
  return typeof document === "undefined" ? "" : decodeURIComponent(document.cookie.split("; ").find((v) => v.startsWith("si_csrf="))?.slice(8) || "");
}
export async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers);
  if (options.body && !(options.body instanceof FormData)) headers.set("Content-Type", "application/json");
  if (options.method && options.method !== "GET") headers.set("X-CSRF-Token", csrf());
  const response = await fetch(ROOT + path, { ...options, headers, credentials: "same-origin", cache: "no-store" });
  if (!response.ok) {
    let detail = `Erreur HTTP ${response.status}`;
    try { const body = await response.json(); detail = typeof body.detail === "string" ? body.detail : "Données invalides ou accès refusé."; } catch { /* Proxy response. */ }
    if (response.status === 401 && path !== "/auth/login") window.dispatchEvent(new Event("session-expired"));
    throw new ApiError(detail, response.status);
  }
  return response.json() as Promise<T>;
}
export const post = <T,>(path: string, body?: unknown) => request<T>(path, { method: "POST", body: body === undefined ? undefined : JSON.stringify(body) });
export const put = <T,>(path: string, body: unknown) => request<T>(path, { method: "PUT", body: JSON.stringify(body) });
export const patch = <T,>(path: string, body: unknown) => request<T>(path, { method: "PATCH", body: JSON.stringify(body) });
export function reportError(error: unknown) {
  window.dispatchEvent(new CustomEvent("api-error", { detail: error instanceof Error ? error.message : "Service indisponible" }));
}
export async function perform<T>(work: () => Promise<T>): Promise<T | undefined> {
  try { return await work(); } catch (error) { reportError(error); return undefined; }
}
export const api = {
  login: (email: string, password: string, totp?: string, remember = false) => post<{ ok: boolean }>("/auth/login", { email, password, totp: totp || null, remember }),
  logout: () => post("/auth/logout"), me: () => request<SessionUser>("/auth/me"),
  bootstrap: (signal?: AbortSignal) => request<Bootstrap>("/bootstrap", { signal }),
  approve: (draft: Message["draft"]) => post<{ status: string }>(`/drafts/${draft.id}/approve`, { version: draft.version }),
  send: (draft: Message["draft"], template?: unknown) => post(`/drafts/${draft.id}/send`, { version: draft.version, template: template || null }),
  createDraft: (id: string, body: { text?: string; instruction?: string }) => post(`/messages/${id}/drafts`, body),
  createTemplateDraft: (id: string, name: string, language: string, parameters: Record<string, string[]>) => post(`/messages/${id}/template-drafts`, { name, language, parameters }),
  reject: (id: string) => post(`/messages/${id}/reject`), escalate: (id: string) => post(`/messages/${id}/escalate`),
  saveCategory: (cat: Category) => {
    const body = { name: cat.name, desc: cat.desc, risk: ["Faible", "Moyen", "Élevé", "Critique"].indexOf(cat.risk), kw: cat.kw.filter((s) => s.trim()), pos: cat.pos.filter((s) => s.trim()), neg: cat.neg.filter((s) => s.trim()), attachments: cat.attachments, actions: cat.actions, assignee_id: cat.assignee_id || null };
    return cat.id.startsWith("new-") ? post<{ job_id: string }>("/categories", body) : put<{ job_id: string }>(`/categories/${cat.id}`, body);
  },
  exportCandidates: async (rows: Candidate[]) => {
    const response = await fetch(ROOT + "/candidates/export.xlsx?ids=" + encodeURIComponent(rows.map((r) => r.id).join(",")), { credentials: "same-origin" });
    if (!response.ok) throw new ApiError("Export refusé", response.status);
    const url = URL.createObjectURL(await response.blob());
    const link = document.createElement("a"); link.href = url; link.download = "candidats_social_inbox.xlsx"; link.click();
    setTimeout(() => URL.revokeObjectURL(url), 2000);
  },
};
