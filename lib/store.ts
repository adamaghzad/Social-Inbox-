/* Store réactif minimal : données mutables + abonnement via useSyncExternalStore.
   Même modèle que le prototype (mutation en place + emit), prêt pour un vrai backend. */
"use client";

import { useSyncExternalStore } from "react";
import { mockApi } from "./mockApi";
import type { Message, Category, Candidate, JobState, SpamRow, HardRule } from "./types";

const listeners = new Set<() => void>();
let version = 0;

export function emit() {
  version++;
  listeners.forEach((l) => l());
}
function subscribe(cb: () => void) {
  listeners.add(cb);
  return () => { listeners.delete(cb); };
}
/** Re-rend le composant à chaque emit(). */
export function useTick(): number {
  return useSyncExternalStore(subscribe, () => version, () => 0);
}

export interface ReclassRow { id: string; from: string; excerpt: string; old: string; score: number }
export interface CheckRow extends ReclassRow { verdict: string | null }
export interface RejRow extends ReclassRow { why: string }

export const PENDING = ["À valider", "2e validation requise", "Escaladé"];

export const state = {
  messages: mockApi.messages as unknown as Message[],
  demoMessage: mockApi.demoMessage as unknown as Message,
  filter: "pending",
  q: "",
  selectedId: "m1",
  editingDraft: false,
  demoPending: true,
  spamTab: "suspects",
  categories: mockApi.categories as unknown as Category[],
  catSel: "stage",
  reclassTab: "sure",
  job: { phase: "idle", auto: true, progress: 0, count: 0, applied: false } as JobState,
  candidates: mockApi.candidates as unknown as Candidate[],
  candSel: "c1",
  candQ: "",
  candSkill: "",
  candAvail: "",
  candType: "",
  suggVisible: true,
  authed: false,
};

/* ---- authentification (démo) : persistance locale, prête pour une vraie session ---- */
const AUTH_KEY = "si_authed";
export function syncAuthFromStorage() {
  let v = false;
  try { v = localStorage.getItem(AUTH_KEY) === "1"; } catch { v = false; }
  if (v !== state.authed) { state.authed = v; emit(); }
}
export function setAuthed(v: boolean) {
  state.authed = v;
  try {
    if (v) localStorage.setItem(AUTH_KEY, "1");
    else localStorage.removeItem(AUTH_KEY);
  } catch { /* SSR / storage indisponible */ }
  emit();
}

export const spam = {
  counters: mockApi.spam.counters as { blocked: number; suspects: number; fp: string; quarantine: number; rail: number },
  lists: mockApi.spam.lists as unknown as Record<string, SpamRow[]>,
  blocklist: mockApi.spam.blocklist as string[],
  settings: mockApi.spam.settings as { links: boolean; neutralize: boolean; quarantineExec: boolean },
};

export const reclass = mockApi.reclass as unknown as {
  jobId: string; category: string; total: number;
  tabs: { sure: ReclassRow[]; check: CheckRow[]; rejected: RejRow[] };
  counts: { sure: number; check: number; rejected: number };
};

export const rules = mockApi.hardRules as HardRule[];

export function pendingCount(): number {
  return state.messages.filter((m) => PENDING.indexOf(m.status) !== -1).length;
}
export function findMsg(id: string): Message | undefined {
  return state.messages.find((m) => m.id === id);
}
export function filteredMessages(): Message[] {
  const q = state.q.trim().toLowerCase();
  return state.messages.filter((m) => {
    if (state.filter === "pending" && PENDING.indexOf(m.status) === -1 && !m._touched) return false;
    if (state.filter === "eleve" && m.risk !== "Élevé") return false;
    if (state.filter === "critique" && m.risk !== "Critique") return false;
    if (state.filter === "facture" && m.category !== "Facture") return false;
    if (q && (m.sender + " " + m.preview + " " + m.text).toLowerCase().indexOf(q) === -1) return false;
    return true;
  });
}
export function touch(m: Message) { m._touched = true; }
export function clearTouched() { state.messages.forEach((m) => { delete m._touched; }); }

export const REDUCE =
  typeof window !== "undefined" &&
  typeof window.matchMedia === "function" &&
  window.matchMedia("(prefers-reduced-motion: reduce)").matches;
