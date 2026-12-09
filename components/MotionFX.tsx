"use client";
/* Micro-interactions globales : spotlight qui suit le curseur + ripple sur les boutons. */
import { useEffect } from "react";

export default function MotionFX() {
  useEffect(() => {
    let raf = 0;
    const onMove = (e: MouseEvent) => {
      if (raf) return;
      raf = requestAnimationFrame(() => {
        raf = 0;
        const t = e.target as Element | null;
        const c = t && t.closest ? t.closest(".kpi,.ch-card,.card.hoverable") : null;
        if (!c) return;
        const el = c as HTMLElement;
        const r = el.getBoundingClientRect();
        el.style.setProperty("--mx", e.clientX - r.left + "px");
        el.style.setProperty("--my", e.clientY - r.top + "px");
      });
    };
    const onClick = (e: MouseEvent) => {
      const t = e.target as Element | null;
      const b = t && t.closest ? t.closest(".btn") : null;
      if (!b || (b as HTMLButtonElement).disabled) return;
      const el = b as HTMLElement;
      const r = el.getBoundingClientRect();
      if (!r.width) return;
      const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      if (reduce) return;
      const size = Math.max(r.width, r.height) * 2.2;
      const cx = e.clientX || r.left + r.width / 2;
      const cy = e.clientY || r.top + r.height / 2;
      const rp = document.createElement("span");
      rp.className = "rp";
      rp.style.width = rp.style.height = size + "px";
      rp.style.left = cx - r.left - size / 2 + "px";
      rp.style.top = cy - r.top - size / 2 + "px";
      el.appendChild(rp);
      setTimeout(() => rp.remove(), 650);
    };
    document.addEventListener("mousemove", onMove);
    document.addEventListener("click", onClick);
    return () => {
      document.removeEventListener("mousemove", onMove);
      document.removeEventListener("click", onClick);
      if (raf) cancelAnimationFrame(raf);
    };
  }, []);

  return null;
}
