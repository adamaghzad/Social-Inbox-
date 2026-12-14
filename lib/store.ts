"use client";
import { useSyncExternalStore } from "react";
import { api, request, reportError, type Bootstrap, type Stats, type RemoteJob, type SpamData, type ReclassRow } from "./api";
import type { Message, Category, Candidate, JobState, HardRule } from "./types";
export type { ReclassRow } from "./api";
export interface CheckRow extends ReclassRow { verdict: string | null }
export interface RejRow extends ReclassRow { why: string }
const listeners = new Set<() => void>();
let version = 0;
export function emit() { version++; listeners.forEach((listener) => listener()); }
function subscribe(listener: () => void) { listeners.add(listener); return () => { listeners.delete(listener); }; }
export function useTick() { return useSyncExternalStore(subscribe, () => version, () => 0); }
export const PENDING = ["À valider", "2e validation requise", "Escaladé", "Approuvé", "En file d’envoi", "Reçu", "Échec"];
const emptyStats: Stats = { kpis: [], channels: [], days: [], riskDist: [], quality: [], delays: [], suggestion: { count: 0, topic: "" } };
export const dashboard = {
  user: null as Bootstrap["user"] | null, stats: emptyStats, channels: [] as Bootstrap["channels"], team: [] as Bootstrap["team"],
  riskPolicies: [] as Bootstrap["riskPolicies"], riskStats: { distribution: [], quality: [] } as Bootstrap["riskStats"],
  candidateStatuses: ["Nouveau", "À étudier", "Entretien", "Refusé", "Archivé"],
};
export const state = {
  messages: [] as Message[], filter: "pending", q: "", selectedId: "", editingDraft: false,
  messageTotal: 0, messageOffset: 0, messageLimit: 50, pendingTotal: 0, messagesLoading: false,
  spamTab: "suspects", categories: [] as Category[], catSel: "", categoryDirty: false,
  reclassTab: "sure", job: { phase: "idle", auto: false, progress: 0, count: 0, applied: false } as JobState,
  candidates: [] as Candidate[], candSel: "", candQ: "", candSkill: "", candAvail: "", candType: "",
  suggVisible: false, authed: false,
};
export const spam: SpamData = { counters: { blocked: 0, suspects: 0, fp: "Non évalué", quarantine: 0, rail: 0 },
  lists: { suspects: [], spam: [], quarantine: [], newsletters: [] }, blocklist: [], allowlist: [], settings: { links: true, neutralize: true, quarantineExec: true } };
export const rules: HardRule[] = [];
export const reclass = { jobId: "", category: "", total: 0, tabs: { sure: [], check: [], rejected: [] } as RemoteJob["tabs"], counts: { sure: 0, check: 0, rejected: 0 }, error: "" };
export function applyJob(job: RemoteJob) {
  Object.assign(reclass, { jobId: job.id, category: job.category, total: job.total, tabs: job.tabs, counts: job.counts, error: job.error || "" });
  state.job = { phase: job.status === "done" ? "done" : job.status === "applied" ? "applied" : ["queued", "running"].includes(job.status) ? "running" : "idle", auto: false, progress: job.progress, count: job.processed, applied: job.status === "applied" };
  emit();
}
let refreshId = 0;
let controller: AbortController | null = null;
let events: EventSource | null = null;
let eventCursor = 0;
let debounce: ReturnType<typeof setTimeout> | undefined;
let messageDebounce: ReturnType<typeof setTimeout> | undefined;
let messageController: AbortController | null = null;
let messageRequestId = 0;
let lastQuery = "";
export async function loadMessages(offset = state.messageOffset) {
  state.messageOffset = Math.max(0, offset);
  const id = ++messageRequestId;
  messageController?.abort(); messageController = new AbortController();
  const params = new URLSearchParams({ offset: String(state.messageOffset), limit: String(state.messageLimit), q: state.q });
  if (state.filter === "pending") params.set("status", "pending");
  if (state.filter === "eleve") params.set("risk", "2");
  if (state.filter === "critique") params.set("risk", "3");
  if (state.filter === "facture") params.set("category", state.categories.find((c) => c.name === "Facture")?.id || "__missing__");
  const key = params.toString();
  state.messagesLoading = true; emit();
  try {
    const data = await request<{ items: Message[]; total: number }>(`/messages?${key}`, { signal: messageController.signal });
    if (id !== messageRequestId) return;
    const previous = new Map(state.messages.map((m) => [m.id, m]));
    state.messages = data.items.map((m) => {
      const old = previous.get(m.id);
      const arrived = lastQuery === key && state.messageOffset === 0 && previous.size > 0 && !old;
      const drafted = old && !old.draft.id && m.draft.id;
      return { ...m, ...(arrived || drafted ? { _phase: m.status === "Reçu" ? "skel" as const : "typing" as const } : {}) };
    });
    lastQuery = key; state.messageTotal = data.total;
    if (!state.messages.some((m) => m.id === state.selectedId)) state.selectedId = state.messages[0]?.id || "";
  } catch (error) {
    if (!(error instanceof Error && error.name === "AbortError")) throw error;
  } finally { if (id === messageRequestId) { state.messagesLoading = false; emit(); } }
}
export function searchMessages() {
  clearTimeout(messageDebounce); state.messageOffset = 0;
  messageDebounce = setTimeout(() => { void loadMessages(0).catch(reportError); }, 300);
}
export async function refresh() {
  const id = ++refreshId;
  controller?.abort(); controller = new AbortController();
  try {
    const data = await api.bootstrap(controller.signal);
    if (id !== refreshId) return;
    eventCursor = data.eventCursor;
    state.pendingTotal = data.pendingTotal || 0;
    if (!state.categoryDirty) state.categories = data.categories;
    state.candidates = data.candidates;
    if (!state.catSel) state.catSel = data.categories[0]?.id || "";
    if (!state.candSel) state.candSel = data.candidates[0]?.id || "";
    dashboard.user = data.user; dashboard.stats = data.stats; dashboard.channels = data.channels; dashboard.team = data.team;
    state.suggVisible = data.stats.suggestion.count > 0;
    dashboard.riskPolicies = data.riskPolicies; dashboard.riskStats = data.riskStats;
    if (data.spam) Object.assign(spam, data.spam);
    rules.splice(0, rules.length, ...data.hardRules);
    const job = data.jobs?.find((j) => j.id === reclass.jobId) || data.jobs?.[0];
    if (job) applyJob(job);
    if (data.user.role !== "reader") await loadMessages();
    state.authed = true; emit();
  } catch (error) {
    if (error instanceof Error && error.name === "AbortError") return;
    throw error;
  }
}
export function connectEvents() {
  if (events) return;
  events = new EventSource(`/api/v1/events?after=${eventCursor}`);
  events.addEventListener("update", (event) => {
    const update = JSON.parse((event as MessageEvent<string>).data) as { kind: string };
    eventCursor = Math.max(eventCursor, Number((event as MessageEvent<string>).lastEventId) || 0);
    if (["message.received", "risk.alert", "sla.breached"].includes(update.kind)) window.dispatchEvent(new CustomEvent("inbox-notification", { detail: update.kind }));
    clearTimeout(debounce); debounce = setTimeout(() => { void refresh().catch(reportError); }, 250);
  });
  events.addEventListener("session_expired", () => { setAuthed(false); window.dispatchEvent(new Event("session-expired")); });
}
export async function syncAuthFromStorage() {
  try { await api.me(); await refresh(); connectEvents(); } catch { setAuthed(false); }
}
export function setAuthed(value: boolean) {
  state.authed = value;
  if (!value) {
    events?.close(); events = null; controller?.abort(); refreshId++; clearTimeout(debounce);
    messageController?.abort(); messageRequestId++; clearTimeout(messageDebounce); lastQuery = "";
    eventCursor = 0;
    state.messages = []; state.categories = []; state.candidates = []; state.categoryDirty = false;
    state.messageOffset = state.messageTotal = state.pendingTotal = 0; state.messagesLoading = false;
    dashboard.user = null; dashboard.team = []; dashboard.channels = []; dashboard.stats = emptyStats; rules.length = 0;
    Object.assign(spam, { lists: { suspects: [], spam: [], quarantine: [], newsletters: [] }, blocklist: [], allowlist: [], counters: { blocked: 0, suspects: 0, fp: "Non évalué", quarantine: 0, rail: 0 } });
    Object.assign(reclass, { jobId: "", category: "", total: 0, tabs: { sure: [], check: [], rejected: [] }, counts: { sure: 0, check: 0, rejected: 0 }, error: "" });
    state.job = { phase: "idle", auto: false, progress: 0, count: 0, applied: false }; state.selectedId = state.catSel = state.candSel = "";
  }
  emit();
}
export function pendingCount() { return state.pendingTotal; }
export function findMsg(id: string) { return state.messages.find((m) => m.id === id); }
export function filteredMessages() {
  const query = state.q.trim().toLocaleLowerCase();
  return state.messages.filter((m) => {
    if (state.filter === "pending" && !PENDING.includes(m.status) && !m._touched) return false;
    if (state.filter === "eleve" && m.risk !== "Élevé") return false;
    if (state.filter === "critique" && m.risk !== "Critique") return false;
    if (state.filter === "facture" && m.category !== "Facture") return false;
    return !query || (m.sender + m.contact + m.preview + m.text).toLocaleLowerCase().includes(query);
  });
}
export function touch(m: Message) { m._touched = true; }
export function clearTouched() { state.messages.forEach((m) => { delete m._touched; }); }
export const REDUCE = typeof window !== "undefined" && typeof window.matchMedia === "function" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
