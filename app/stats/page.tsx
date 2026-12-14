"use client";
/* Écran 7 — Statistiques : KPIs, canaux, jours, distribution, qualité, délais, suggestion. */

import { useEffect, useRef, useState } from "react";
import { emit, useTick, state, dashboard, refresh } from "@/lib/store";
import { post, perform } from "@/lib/api";
import { riskPill, I } from "@/lib/ui";
import { useToast } from "@/components/Toasts";

const DIST_COLOR: Record<string, string> = {
  "Faible": "#059669", "Moyen": "#CA8A04", "Élevé": "#EA580C", "Critique": "#DC2626",
};
const CH_CLS: Record<string, string> = { Email: "email", WhatsApp: "whatsapp", Telegram: "telegram", Facebook: "facebook" };

function CountUp({ to }: { to: number }) {
  const [v, setV] = useState(0);
  useEffect(() => {
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (reduce) { setV(to); return; }
    const t0 = performance.now();
    let raf = 0;
    const tick = (now: number) => {
      const p = Math.min(1, (now - t0) / 900);
      setV(Math.round(to * (1 - Math.pow(1 - p, 3))));
      if (p < 1) raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [to]);
  return <span className="count" data-to={to}>{v.toLocaleString("fr-FR")}</span>;
}

export default function StatsPage() {
  useTick();
  const toast = useToast();
  const S = dashboard.stats as {
    kpis: { label: string; to: number; unit: string; note: string }[];
    channels: { name: string; color: string; value: number }[];
    days: { d: string; v: number }[];
    riskDist: { level: string; pct: number }[];
    quality: { cat: string; p: number; r: number; f: number; bold?: boolean }[];
    delays: { level: string; median: string; target: string; met: number }[];
    suggestion: { count: number; topic: string };
  };
  const maxDay = Math.max(1, ...S.days.map((d) => d.v));
  const maxCh = Math.max(1, ...S.channels.map((c) => c.value));
  const [sugg, setSugg] = useState(state.suggVisible);
  useEffect(() => { setSugg(S.suggestion.count > 0); }, [S.suggestion.count]);
  const chartRef = useRef<HTMLDivElement>(null);

  /* les barres démarrent à 0 (CSS) puis poussent après peinture */
  useEffect(() => {
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const raf = requestAnimationFrame(() => {
      document.querySelectorAll<HTMLElement>(".hfill,.dist-fill").forEach((el) => {
        el.style.width = (el.dataset.w || "0") + "%";
      });
      if (reduce) chartRef.current?.classList.add("go");
      else chartRef.current?.classList.add("go");
    });
    return () => cancelAnimationFrame(raf);
  }, []);

  return (
    <div className="page stagger">
      <div className="page-head">
        <div>
          <h1>Statistiques</h1>
          <div className="sub">14 derniers jours · mesure, pas d&apos;estimation — tout est calculé sur les événements d&apos;audit.</div>
        </div>
      </div>

      <div className="kpis">
        {S.kpis.map((k, i) => (
          <div className="kpi" key={k.label} style={{ animationDelay: `${i * 60}ms` }}>
            <div className="k-label">{k.label}</div>
            <div className="k-val">
              <CountUp to={k.to} />
              {k.unit ? <span className="unit">{k.unit}</span> : null}
            </div>
            <div className="k-note">{k.note}</div>
          </div>
        ))}
      </div>

      <div className="grid two-col" style={{ gridTemplateColumns: "1fr 1fr", alignItems: "start" }}>
        <div className="card" style={{ padding: 20, animationDelay: "240ms" }}>
          <div className="sec-title">Volume par canal</div>
          {S.channels.map((c) => (
            <div className="hbar" key={c.name}>
              <div className="hb-label"><span className={`tag t-${CH_CLS[c.name]}`}>{c.name}</span></div>
              <div className="track">
                <div className="fill hfill" data-w={Math.round((c.value / maxCh) * 100)} style={{ background: c.color }} />
              </div>
              <div className="hb-val">{c.value}</div>
            </div>
          ))}
          <div className="label" style={{ marginTop: 6 }}>
            Total {S.channels.reduce((a, c) => a + c.value, 0)} messages
          </div>
        </div>

        <div className="card" style={{ padding: 20, animationDelay: "300ms" }}>
          <div className="sec-title">Répartition du risque</div>
          {S.riskDist.map((d) => (
            <div className="dist-row" key={d.level}>
              <div>{riskPill(d.level)}</div>
              <div className="track">
                <div className="fill dist-fill" data-w={d.pct} style={{ background: DIST_COLOR[d.level] }} />
              </div>
              <div style={{ textAlign: "right", fontWeight: 700, fontVariantNumeric: "tabular-nums" }}>{d.pct} %</div>
            </div>
          ))}
          <div className="callout" style={{ marginTop: 12 }}>
            {I.info()}
            <span>Les messages <strong>Critique</strong> n&apos;ont jamais été envoyés sans double validation.</span>
          </div>
        </div>
      </div>

      <div className="card" style={{ padding: 20, marginTop: 20, animationDelay: "360ms" }}>
        <div className="sec-title">Messages par jour</div>
        <div className="chart-days" id="dayChart" ref={chartRef}>
          {S.days.map((d, i) => (
            <div className="day" key={d.d}>
              <span className="dv" style={{ transitionDelay: `${650 + i * 45}ms` }}>{d.v}</span>
              <div
                className="dbar"
                style={{ ["--h" as string]: `${Math.round((d.v / maxDay) * 100)}%`, transitionDelay: `${i * 45}ms` } as React.CSSProperties}
              />
              <span className="dl">{d.d}</span>
            </div>
          ))}
        </div>
      </div>

      <div className="grid two-col" style={{ gridTemplateColumns: "1fr 1fr", alignItems: "start", marginTop: 20 }}>
        <div className="tbl-wrap" style={{ animationDelay: "420ms" }}>
          <table className="tbl">
            <thead><tr><th>Qualité de la classification</th><th>Précision</th><th>Rappel</th><th>F1</th></tr></thead>
            <tbody>
              {!S.quality.length ? <tr><td colSpan={4}>Non évaluée — un jeu annoté indépendant est nécessaire.</td></tr> : null}
              {S.quality.map((q) => (
                <tr key={q.cat} style={q.bold ? { background: "#F4F5FA" } : undefined}>
                  <td className="cell-main" style={q.bold ? { fontWeight: 700 } : undefined}>{q.cat}</td>
                  <td className="num">{q.p} %</td>
                  <td className="num">{q.r} %</td>
                  <td className="num">{q.f} %</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="tbl-wrap" style={{ animationDelay: "480ms" }}>
          <table className="tbl">
            <thead><tr><th>Délai de réponse par risque</th><th>Médiane</th><th>Cible</th><th>Respecté</th></tr></thead>
            <tbody>
              {S.delays.map((d) => (
                <tr key={d.level}>
                  <td>{riskPill(d.level)}</td>
                  <td className="num">{d.median}</td>
                  <td className="num">{d.target}</td>
                  <td className="num" style={{ color: d.met >= 95 ? "#065F46" : "#854D0E" }}>{d.met} %</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {sugg ? (
        <div className="sugg" style={{ marginTop: 20, animationDelay: "540ms" }}>
          <div>
            <h3>{S.suggestion.count} messages parlent de « {S.suggestion.topic} »</h3>
            <p>Cluster non classé détecté par UMAP + HDBSCAN — créer la catégorie maintenant ?</p>
          </div>
          <div className="row-line">
            <button
              className="btn btn-primary" id="suggCreate"
              onClick={() => {
                void perform(async () => { await post(`/category-suggestions/${dashboard.stats.suggestion.id}/accept`); await refresh(); setSugg(false); toast("ok", "Catégorie créée", "Reclassement en file."); });
              }}
            >
              Créer la catégorie
            </button>
            <button
              className="btn btn-secondary" id="suggIgnore"
              onClick={() => {
                void perform(async () => { await post(`/category-suggestions/${dashboard.stats.suggestion.id}/dismiss`); await refresh(); setSugg(false); toast("info", "Suggestion ignorée"); });
              }}
            >
              Ignorer
            </button>
          </div>
        </div>
      ) : null}
    </div>
  );
}
