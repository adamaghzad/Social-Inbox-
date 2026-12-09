"use client";
/* Toasts glass avec barre de compte à rebours — contexte React. */
import { createContext, useCallback, useContext, useRef, useState, type ReactNode } from "react";
import { I } from "@/lib/ui";

type ToastType = "ok" | "warn" | "err" | "info";
interface ToastItem { id: number; type: ToastType; text: string; sub?: string; out?: boolean }

const ToastCtx = createContext<(type: ToastType, text: string, sub?: string) => void>(() => {});
export function useToast() { return useContext(ToastCtx); }

const ICONS: Record<ToastType, ReactNode> = { ok: I.ok(), warn: I.warn(), err: I.err(), info: I.info() };

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([]);
  const seq = useRef(0);

  const push = useCallback((type: ToastType, text: string, sub?: string) => {
    const id = ++seq.current;
    setItems((prev) => [...prev.slice(-3), { id, type, text, sub }]);
    setTimeout(() => setItems((prev) => prev.map((t) => (t.id === id ? { ...t, out: true } : t))), 4400);
    setTimeout(() => setItems((prev) => prev.filter((t) => t.id !== id)), 4750);
  }, []);

  return (
    <ToastCtx.Provider value={push}>
      {children}
      <div className="toasts" id="toasts" aria-live="polite" aria-atomic="false">
        {items.map((t) => (
          <div key={t.id} className={`toast ${t.type}${t.out ? " out" : ""}`} role="status">
            <span className="t-ic">{ICONS[t.type]}</span>
            <span className="t-txt">
              {t.text}
              {t.sub ? <span className="t-sub">{t.sub}</span> : null}
            </span>
          </div>
        ))}
      </div>
    </ToastCtx.Provider>
  );
}
