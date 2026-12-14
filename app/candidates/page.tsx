"use client";
/* Écran 6 — Candidats (CV) : filtres, table, panneau détail, statuts, export CSV réel. */

import { state, emit, useTick, dashboard, refresh } from "@/lib/store";
import { api, patch, perform } from "@/lib/api";
import type { Candidate } from "@/lib/types";
import { I, ChTag } from "@/lib/ui";
import { useToast } from "@/components/Toasts";

function stChipCand(s: string) {
  const cls = s === "Entretien" ? "st-sent" : s === "Refusé" ? "st-rejected" : s === "Archivé" ? "st-neutral" : "st-pending";
  return <span className={`st ${cls}`}>{s}</span>;
}

function Sel({ id, label, opts, val, onChange }: {
  id: string; label: string; opts: string[]; val: string; onChange: (v: string) => void;
}) {
  return (
    <select className="select" id={id} style={{ width: "auto", minWidth: 150 }} aria-label={label}
      value={val || opts[0]} onChange={(e) => onChange(e.target.value)}>
      {opts.map((o) => <option key={o}>{o}</option>)}
    </select>
  );
}

function Detail({ c }: { c: Candidate }) {
  const toast = useToast();
  const initials = c.name.split(" ").map((w) => w[0]).join("").slice(0, 2);
  return (
    <>
      <div className="det-head">
        <div className="det-avatar">{initials}</div>
        <div>
          <h3 style={{ fontSize: 16 }}>{c.name}</h3>
          <div className="muted" style={{ fontSize: 12.5 }}>{c.school}</div>
        </div>
      </div>
      <div className="det-sec"><span className="label">Formation</span><div style={{ fontSize: 13 }}>{c.formation}</div></div>
      <div className="det-sec">
        <span className="label">Compétences</span>
        <div className="tags-wrap">{c.skills.map((s) => <span className="kw" key={s}>{s}</span>)}</div>
      </div>
      <div className="det-sec"><span className="label">Langues</span><div style={{ fontSize: 13 }}>{c.languages.join(" · ")}</div></div>
      <div className="det-sec">
        <span className="label">Type & disponibilité</span>
        <div style={{ fontSize: 13 }}>{`${c.type} · ${c.duration} · ${c.availability}`}</div>
      </div>
      <div className="det-sec"><span className="label">Contact</span><div style={{ fontSize: 13 }}>{c.contact}</div></div>
      <div className="det-sec">
        <span className="label">Fichiers joints</span>
        <div className="det-files">
          {c.files.map((f) => (
            <div className="file-line" key={f.n}>
              <span aria-hidden="true">📄</span>
              <span>
                <span className="fn">{f.n}</span>
                <div className="att-scan" style={{ marginTop: 3 }}>{I.check()}{f.m}</div>
              </span>
            </div>
          ))}
        </div>
      </div>
      <div className="det-sec">
        <label className="label" htmlFor="cStatus">Statut</label>
        <select
          id="cStatus" className="select" style={{ marginTop: 6 }} value={c.status}
          onChange={(e) => {
            const status = e.target.value;
            void perform(async () => { await patch(`/candidates/${c.id}`, { status }); await refresh(); toast("ok", "Statut mis à jour", `${c.name} → ${status}`); });
          }}
        >
          {dashboard.candidateStatuses.map((s) => <option key={s}>{s}</option>)}
        </select>
      </div>
      <div className="det-sec" style={{ display: "grid", gap: 8 }}>
        <button className="btn btn-primary btn-block"
          id="cDraft" onClick={() => { void perform(async () => { await api.createDraft(c.message_id!, {}); await refresh(); toast("ok", "Brouillon créé", "Disponible dans la boîte de validation."); }); }}>
          Brouillon de réponse
        </button>
        <button
          className="btn btn-secondary btn-block" id="cArchive"
          onClick={() => {
            void perform(async () => { await patch(`/candidates/${c.id}`, { status: "Archivé" }); await refresh(); toast("warn", `${c.name} archivé`, "Conservation limitée à 12 mois."); });
          }}
        >
          Archiver
        </button>
      </div>
    </>
  );
}

export default function CandidatesPage() {
  useTick();
  const toast = useToast();
  const all = state.candidates;
  const q = state.candQ.trim().toLowerCase();
  const rows = all.filter((c) => {
    if (q && (c.name + " " + c.school + " " + c.skills.join(" ")).toLowerCase().indexOf(q) === -1) return false;
    if (state.candSkill && c.skills.indexOf(state.candSkill) === -1) return false;
    if (state.candAvail && c.availability !== state.candAvail) return false;
    if (state.candType && c.type !== state.candType) return false;
    return true;
  });
  const skills = Array.from(new Set(all.flatMap((c) => c.skills))).sort();
  const avails = Array.from(new Set(all.map((c) => c.availability)));
  const types = Array.from(new Set(all.map((c) => c.type)));
  const sel = all.find((c) => c.id === state.candSel) || rows[0] || all[0];

  async function exportCsv() {
    await perform(async () => { await api.exportCandidates(rows); toast("ok", "Export généré", `${rows.length} candidats · candidats_social_inbox.xlsx`); });
  }

  return (
    <div className="page stagger">
      <div className="page-head">
        <div>
          <h1>Candidats (CV)</h1>
          <div className="sub">{all.length} candidats · extraction des CV, avec provenance pour chaque valeur.</div>
        </div>
        <button className="btn btn-secondary" id="exportBtn" onClick={exportCsv}>{I.down()} Exporter en Excel</button>
      </div>

      <div className="card" style={{ padding: "14px 16px", marginBottom: 16, animationDelay: "60ms" }}>
        <div className="row-line" style={{ flexWrap: "wrap" }}>
          <div className="search" style={{ flex: 1, minWidth: 220 }}>
            {I.search()}
            <input
              id="cq" className="input" type="search" placeholder="Nom, école, compétence…" aria-label="Rechercher un candidat"
              value={state.candQ}
              onChange={(e) => { state.candQ = e.target.value; emit(); }}
            />
          </div>
          <Sel id="cskill" label="Compétence" opts={["Toutes", ...skills]} val={state.candSkill}
            onChange={(v) => { state.candSkill = v === "Toutes" ? "" : v; emit(); }} />
          <Sel id="cavail" label="Disponibilité" opts={["Toutes", ...avails]} val={state.candAvail}
            onChange={(v) => { state.candAvail = v === "Toutes" ? "" : v; emit(); }} />
          <Sel id="ctype" label="Type" opts={["Tous", ...types]} val={state.candType}
            onChange={(v) => { state.candType = v === "Tous" ? "" : v; emit(); }} />
        </div>
      </div>

      <div className="grid two-col" style={{ gridTemplateColumns: "1fr 340px", alignItems: "start" }}>
        <div className="tbl-wrap" style={{ animationDelay: "120ms" }}>
          <table className="tbl">
            <thead>
              <tr><th>Candidat</th><th>Compétences</th><th>Type</th><th>Disponibilité</th><th>Canal</th><th>Statut</th></tr>
            </thead>
            <tbody>
              {rows.length ? rows.map((c) => (
                <tr
                  key={c.id}
                  data-cand={c.id}
                  style={{ cursor: "pointer", background: c.id === state.candSel ? "#EEF0FB" : undefined }}
                  onClick={() => { state.candSel = c.id; emit(); }}
                >
                  <td>
                    <div className="cell-main">{c.name}</div>
                    <div className="cell-sub">{c.school}</div>
                  </td>
                  <td>{c.skills.map((s) => <span className="kw" key={s} style={{ margin: "2px 4px 2px 0" }}>{s}</span>)}</td>
                  <td>{c.type}<div className="cell-sub">{c.duration}</div></td>
                  <td className="num">{c.availability}</td>
                  <td><ChTag ch={c.channel} /></td>
                  <td>{stChipCand(c.status)}</td>
                </tr>
              )) : (
                <tr><td colSpan={6}><div className="empty-inline">Aucun candidat ne correspond à ces filtres.</div></td></tr>
              )}
            </tbody>
          </table>
        </div>
        <div className="card det-panel" style={{ padding: 18, animationDelay: "180ms" }}>
          {sel ? <Detail c={sel} /> : null}
        </div>
      </div>

      <div className="callout" style={{ marginTop: 16, animationDelay: "240ms" }}>
        {I.shield()}
        <span>
          <strong>Conservation 12 mois</strong> — les candidats sont supprimés automatiquement ;
          suppression possible à leur demande (RGPD), avec preuve d&apos;audit.
        </span>
      </div>
    </div>
  );
}
