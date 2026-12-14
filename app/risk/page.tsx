"use client";
/* Écran 2 — Risque et politiques : 4 niveaux, règles dures versionnées, distribution, qualité. */

import { useEffect, useState } from "react";
import { post, patch, perform } from "@/lib/api";
import { rules, emit, useTick, dashboard, refresh } from "@/lib/store";
import type { HardRule } from "@/lib/types";
import { riskPill, Meter, I } from "@/lib/ui";
import { useToast } from "@/components/Toasts";

const DIST_COLOR: Record<string, string> = {
  "Faible": "#059669", "Moyen": "#CA8A04", "Élevé": "#EA580C", "Critique": "#DC2626",
};

function RuleRow({ r }: { r: HardRule }) {
  const toast = useToast();
  return (
    <tr>
      <td><div className="cell-main">{r.cond}</div></td>
      <td>{r.to.indexOf("au moins") === 0 ? r.to : riskPill(r.to)}</td>
      <td>
        <button
          className="toggle"
          role="switch"
          aria-checked={r.on}
          aria-label={`Activer la règle : ${r.cond}`}
          onClick={() => {
            void perform(async () => { await patch(`/risk/rules/${r.id}`, { enabled: !r.on }); await refresh(); toast("ok", "Règle enregistrée", "La modification est journalisée."); });
          }}
        />
      </td>
    </tr>
  );
}

export default function RiskPage() {
  useTick();
  const toast = useToast();
  const pol = dashboard.riskPolicies as { level: string; validation: string; auto: string; delay: string; alerts: string }[];
  const st = dashboard.riskStats as {
    distribution: { level: string; pct: number }[];
    quality: { k: string; v: string }[];
  };
  const [showForm, setShowForm] = useState(false);
  const [cond, setCond] = useState("");
  const [to, setTo] = useState("Faible");

  /* barres de distribution : largeur poussée après peinture (transition CSS) */
  useEffect(() => {
    const raf = requestAnimationFrame(() => {
      document.querySelectorAll<HTMLElement>(".dist-fill").forEach((el) => {
        el.style.width = (el.dataset.w || "0") + "%";
      });
    });
    return () => cancelAnimationFrame(raf);
  }, [st]);

  async function addRule() {
    const c = cond.trim();
    if (!c) { toast("err", "La condition est vide"); return; }
    await perform(async () => {
      const terms = c.replace(/^.*?:/, "").split(",").map((s) => s.trim()).filter(Boolean);
      await post("/risk/rules", { condition: c, terms, minimum: ["Faible", "Moyen", "Élevé", "Critique"].indexOf(to), enabled: true });
      await refresh(); setCond(""); setShowForm(false); toast("ok", "Règle ajoutée", `${c} → ${to}`);
    });
  }

  return (
    <div className="page stagger">
      <div className="page-head">
        <div>
          <h1>Risque et politiques</h1>
          <div className="sub">Quatre niveaux, des règles dures versionnées — l&apos;humain garde la main.</div>
        </div>
        <button className="btn btn-primary" id="addRuleBtn" onClick={() => setShowForm((v) => !v)}>
          {I.plus()} Ajouter une règle
        </button>
      </div>

      <div className="grid" style={{ gridTemplateColumns: "repeat(auto-fit,minmax(240px,1fr))", marginBottom: 20 }}>
        {pol.map((p, i) => (
          <div className="card hoverable" key={p.level} style={{ animationDelay: `${i * 60}ms`, padding: 18 }}>
            <div className="row-line" style={{ justifyContent: "space-between", marginBottom: 10 }}>
              {riskPill(p.level)} <Meter risk={p.level} />
            </div>
            <div className="label">Validation</div>
            <div style={{ fontWeight: 600, margin: "3px 0 10px", fontSize: 13 }}>{p.validation}</div>
            <div className="label">Envoi automatique</div>
            <div style={{
              fontWeight: 600, margin: "3px 0 10px", fontSize: 13,
              color: p.auto.indexOf("Jamais") === 0 ? "#991B1B" : p.auto.indexOf("Non") === 0 ? "#854D0E" : "#065F46",
            }}>
              {p.auto}
            </div>
            <div className="label">Délai cible</div>
            <div style={{ fontFamily: "var(--head)", fontSize: 20, fontWeight: 700, margin: "3px 0 10px" }}>{p.delay}</div>
            <div className="label">Alertes</div>
            <div style={{ fontSize: 12.5, color: "var(--muted)", marginTop: 3 }}>{p.alerts}</div>
          </div>
        ))}
      </div>

      <div className="guardrail" style={{ marginBottom: 20 }}>
        <span className="g-dot" />
        Le niveau ne baisse jamais automatiquement — seule une décision humaine documentée peut le faire.
      </div>

      <div className="grid two-col" style={{ gridTemplateColumns: "1.35fr 1fr", alignItems: "start" }}>
        <div style={{ animationDelay: "240ms" }}>
          <div className="sec-title">
            Règles dures <span className="muted" style={{ fontWeight: 400, fontSize: 12 }}>— versions conservées dans l&apos;audit</span>
          </div>
          <div className="tbl-wrap">
            <table className="tbl">
              <thead><tr><th>Condition</th><th>Effet</th><th>Activée</th></tr></thead>
              <tbody id="rulesBody">
                {rules.map((r) => <RuleRow key={r.id} r={r} />)}
              </tbody>
            </table>
          </div>
          {showForm ? (
            <div style={{ marginTop: 14 }}>
              <div className="card" style={{ padding: 16 }}>
                <div className="label" style={{ marginBottom: 8 }}>Nouvelle règle</div>
                <div className="row-line" style={{ flexWrap: "nowrap" }}>
                  <input
                    id="ruleCond"
                    className="input"
                    placeholder="Ex. contient : garantie, SAV…"
                    aria-label="Condition de la règle"
                    value={cond}
                    onChange={(e) => setCond(e.target.value)}
                    onKeyDown={(e) => { if (e.key === "Enter") addRule(); }}
                  />
                  <select id="ruleTo" className="select" style={{ width: 170 }} aria-label="Niveau appliqué" value={to} onChange={(e) => setTo(e.target.value)}>
                    {["Faible", "Moyen", "Élevé", "Critique"].map((l) => <option key={l}>{l}</option>)}
                  </select>
                  <button className="btn btn-primary" id="ruleSave" onClick={addRule}>Ajouter</button>
                  <button className="btn btn-ghost" id="ruleCancel" onClick={() => setShowForm(false)}>Annuler</button>
                </div>
              </div>
            </div>
          ) : null}
        </div>

        <div style={{ animationDelay: "300ms" }}>
          <div className="sec-title">
            Distribution des niveaux <span className="muted" style={{ fontWeight: 400, fontSize: 12 }}>— 30 derniers jours</span>
          </div>
          <div className="card" style={{ padding: 18, marginBottom: 16 }}>
            {st.distribution.map((d) => (
              <div className="dist-row" key={d.level}>
                <div>{riskPill(d.level)}</div>
                <div className="track">
                  <div className="fill dist-fill" data-w={d.pct} style={{ background: DIST_COLOR[d.level] }} />
                </div>
                <div style={{ textAlign: "right", fontWeight: 700, fontVariantNumeric: "tabular-nums" }}>{d.pct} %</div>
              </div>
            ))}
          </div>
          <div className="sec-title">Qualité de la gestion du risque</div>
          <div className="grid" style={{ gridTemplateColumns: "1fr 1fr", gap: 10 }}>
            {st.quality.map((q, i) => (
              <div className="card" key={q.k} style={{ padding: "13px 15px", animationDelay: `${360 + i * 60}ms` }}>
                <div className="label">{q.k}</div>
                <div style={{ fontFamily: "var(--head)", fontSize: 22, fontWeight: 700, marginTop: 4 }}>{q.v}</div>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
