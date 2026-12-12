"use client";
/* Écran 3 — Suspects et spam : KPIs, onglets, actions, liste noire, réglages. */

import { useState } from "react";
import { spam, emit, useTick, refresh } from "@/lib/store";
import { post, request, perform } from "@/lib/api";
import type { SpamRow } from "@/lib/types";
import { I, ChTag, scoreCls } from "@/lib/ui";
import { useToast } from "@/components/Toasts";

const TABS = [
  { id: "suspects", label: "Suspects" },
  { id: "spam", label: "Spam" },
  { id: "quarantine", label: "Quarantaine" },
  { id: "newsletters", label: "Newsletters" },
];

function Kpi({ label, val, unit, note, delay }: { label: string; val: number | string; unit?: string; note: string; delay: number }) {
  return (
    <div className="kpi" style={{ animationDelay: `${delay}ms` }}>
      <div className="k-label">{label}</div>
      <div className="k-val">{val}{unit ? <span className="unit">{unit}</span> : null}</div>
      <div className="k-note">{note}</div>
    </div>
  );
}

export default function SpamPage() {
  useTick();
  const toast = useToast();
  const [tab, setTab] = useState("suspects");
  const [blInput, setBlInput] = useState("");
  const rows = spam.lists[tab] || [];

  function action(e: React.MouseEvent, act: "legit" | "block") {
    const btn = (e.target as HTMLElement).closest("[data-act]") as HTMLElement | null;
    if (!btn) return;
    const tr = btn.closest("tr") as HTMLElement | null;
    if (!tr) return;
    const id = tr.dataset.row!;
    void perform(async () => { await post(`/spam/${id}/review`, { action: act }); await refresh(); toast("ok", act === "legit" ? "Marqué légitime" : "Expéditeur bloqué", "Décision enregistrée côté serveur."); });
  }

  function addBlock() {
    const v = blInput.trim().toLowerCase();
    if (!v) { toast("warn", "Entrez un domaine à bloquer"); return; }
    if (spam.blocklist.indexOf(v) !== -1) { toast("info", "Déjà présent dans la liste noire", v); return; }
    void perform(async () => { await post("/spam/lists", { kind: "block", value: v }); await refresh(); setBlInput(""); toast("ok", "Ajouté à la liste noire", v); });
  }

  const c = spam.counters;

  return (
    <div className="page stagger">
      <div className="page-head">
        <div>
          <h1>Suspects et spam</h1>
          <div className="sub">Filtré avant tout appel au modèle — les spams ne reçoivent jamais de brouillon.</div>
        </div>
      </div>

      <div className="kpis">
        <Kpi label="Spam bloqués" val={c.blocked} note="règles et modèle local si configuré" delay={0} />
        <Kpi label="Suspects à vérifier" val={c.suspects} note="score de 45 à 79" delay={60} />
        <Kpi label="Faux positifs" val={c.fp} note="sur les 7 derniers jours" delay={120} />
        <Kpi label="Phishing en quarantaine" val={c.quarantine} note="liens neutralisés" delay={180} />
      </div>

      <div className="tabs" role="tablist">
        {TABS.map((t) => (
          <button
            key={t.id}
            data-tab={t.id}
            className={`tab${tab === t.id ? " on" : ""}`}
            role="tab"
            aria-selected={tab === t.id}
            onClick={() => setTab(t.id)}
          >
            {t.label}
            <span className="tb-cnt">{spam.lists[t.id].length}</span>
          </button>
        ))}
      </div>

      <div className="tbl-wrap" style={{ marginBottom: 20 }}>
        <table className="tbl">
          <thead>
            <tr><th>Expéditeur</th><th>Canal</th><th>Score</th><th>Raison</th><th style={{ textAlign: "right" }}>Actions</th></tr>
          </thead>
          <tbody id="spamBody">
            {rows.length ? rows.map((r: SpamRow) => (
              <tr key={r.id} data-row={r.id}>
                <td>
                  <div className="cell-main">{r.from}</div>
                  {r.note ? <div className="cell-sub">{r.note}</div> : null}
                </td>
                <td><ChTag ch={r.channel} /></td>
                <td><span className={`score ${scoreCls(r.score)}`}>{r.score}</span></td>
                <td style={{ color: "var(--muted)" }}>{r.reason}</td>
                <td>
                  <div className="acts">
                    <button className="btn btn-secondary btn-sm" data-act="legit" onClick={(e) => action(e, "legit")}>Pas du spam</button>
                    <button className="btn btn-danger btn-sm" data-act="block" onClick={(e) => action(e, "block")}>Bloquer</button>
                  </div>
                </td>
              </tr>
            )) : (
              <tr><td colSpan={5}><div className="empty-inline">Rien dans cet onglet — la file est propre.</div></td></tr>
            )}
          </tbody>
        </table>
      </div>

      <div className="grid two-col" style={{ gridTemplateColumns: "1fr 1fr" }}>
        <div className="card" style={{ padding: 18, animationDelay: "240ms" }}>
          <div className="sec-title">Liste noire</div>
          <div className="row-line" style={{ flexWrap: "nowrap" }}>
            <input
              id="blInput"
              className="input"
              placeholder="domaine ou expéditeur…"
              aria-label="Ajouter à la liste noire"
              value={blInput}
              onChange={(e) => setBlInput(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter") addBlock(); }}
            />
            <button className="btn btn-secondary" onClick={addBlock}>Ajouter</button>
          </div>
          <div className="bl-list" id="blList">
            {spam.blocklist.map((d) => (
              <span className="bl" key={d} data-rm={d}>
                {d}
                <button
                  aria-label={`Retirer ${d} de la liste noire`}
                  onClick={() => {
                    void perform(async () => { const rows = await request<{ id: string; kind: string; value: string }[]>("/spam/lists"); const row = rows.find((r) => r.kind === "block" && r.value === d); if (row) await request(`/spam/lists/${row.id}`, { method: "DELETE" }); await refresh(); toast("info", "Domaine retiré de la liste noire", d); });
                  }}
                >
                  ×
                </button>
              </span>
            ))}
          </div>
          <div className="callout" style={{ marginTop: 14 }}>
            {I.info()}
            <span><strong>Liste blanche :</strong> un expéditeur autorisé ne saute <em>jamais</em> les contrôles antivirus ni les vérifications de phishing.</span>
          </div>
        </div>

        <div className="card" style={{ padding: 18, animationDelay: "300ms" }}>
          <div className="sec-title">Réglages du filtre</div>
          {[
            { id: "links", label: "Analyser les liens des messages", note: "Vérification de réputation des domaines" },
            { id: "neutralize", label: "Neutraliser les liens suspects dans les brouillons", note: "Ils apparaissent en texte brut, non cliquables" },
            { id: "quarantineExec", label: "Quarantaine automatique des fichiers exécutables", note: "Zip, .exe, scripts — blocage ClamAV" },
          ].map((s) => (
            <label className="setting" key={s.id} data-setting={s.id}>
              <input
                type="checkbox"
                checked={(spam.settings as Record<string, boolean>)[s.id]}
                disabled title="Protection obligatoire côté serveur"
              />
              <span>{s.label}<span className="s-note">{s.note}</span></span>
            </label>
          ))}
        </div>
      </div>
    </div>
  );
}
