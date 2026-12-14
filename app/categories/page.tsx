"use client";
/* Écran 4 — Catégories : liste + concepteur en langage naturel, test, reclassement. */

import { useState } from "react";
import { useRouter } from "next/navigation";
import { state, emit, useTick, refresh, reclass, dashboard } from "@/lib/store";
import { api, post, perform } from "@/lib/api";
import type { Category } from "@/lib/types";
import { riskPill, I, spinner } from "@/lib/ui";
import { useToast } from "@/components/Toasts";

function ActLine({ c, k, label }: { c: Category; k: keyof Category["actions"]; label: string }) {
  const toast = useToast();
  return (
    <label className="check-line">
      <input
        data-act-key={k}
        type="checkbox"
        checked={c.actions[k]}
        onChange={(e) => {
          if (k === "autosend" && e.target.checked) {
            toast("err", "Auto-envoi interdit", "Aucun niveau ne peut s'envoyer sans validation humaine.");
            return;
          }
          c.actions[k] = e.target.checked; state.categoryDirty = true; emit();
        }}
      />
      <span>{label}</span>
    </label>
  );
}

export default function CategoriesPage() {
  useTick();
  const toast = useToast();
  const router = useRouter();
  const cats = state.categories;
  const cat = cats.find((c) => c.id === state.catSel) || cats[0];
  const [kw, setKw] = useState("");
  const [testing, setTesting] = useState(false);
  const [result, setResult] = useState<{ matched: number; total: number } | null>(null);
  function newCategory() {
    const c: Category = { id: `new-${crypto.randomUUID()}`, name: "Nouvelle catégorie", count: 0, risk: "Faible", desc: "Décrivez les messages à classer ici.", kw: [], pos: [], neg: [], attachments: ["PDF", "DOCX"], actions: { label: true, assign: false, extract: false, draft: true, notify: false, autosend: false } };
    state.categories.push(c); state.catSel = c.id; state.categoryDirty = true; emit();
  }

  function addKw() {
    const v = kw.trim().toLowerCase();
    if (!v) return;
    if (cat.kw.indexOf(v) !== -1) { toast("info", "Mot-clé déjà présent", v); setKw(""); return; }
    cat.kw.push(v); state.categoryDirty = true; setKw(""); emit();
    toast("ok", "Mot-clé ajouté", v);
  }

  async function test() {
    setTesting(true);
    try {
      const res = await post<{ matched: number; total: number }>("/categories/preview", { name: cat.name, desc: cat.desc, risk: ["Faible", "Moyen", "Élevé", "Critique"].indexOf(cat.risk), kw: cat.kw, pos: cat.pos, neg: cat.neg, attachments: cat.attachments, actions: cat.actions, assignee_id: cat.assignee_id || null });
      setResult(res); toast("ok", "Test terminé", `${res.matched} correspondances sur ${res.total} messages — à examiner.`);
    } catch (error) { await perform(async () => { throw error; }); } finally { setTesting(false); }
  }

  async function save() {
    await perform(async () => {
      const res = await api.saveCategory(cat); state.categoryDirty = false; reclass.jobId = res.job_id;
      await refresh(); state.reclassTab = "sure"; emit();
      toast("ok", "Catégorie enregistrée", "Reclassement créé en tâche de fond."); router.push("/reclassify");
    });
  }

  if (!cat) return <div className="page"><h1>Catégories</h1><p>Aucune catégorie configurée.</p><button className="btn btn-primary" onClick={newCategory}>Créer une catégorie</button></div>;

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>Catégories</h1>
          <div className="sub">Décrivez la catégorie en français courant — le système l&apos;applique et reclassifie l&apos;historique.</div>
        </div>
        <button className="btn btn-primary" onClick={newCategory}>{I.plus()} Nouvelle catégorie</button>
      </div>

      <div className="grid two-col" style={{ gridTemplateColumns: "300px 1fr", alignItems: "start" }}>
        <div className="card stagger" style={{ overflow: "hidden" }}>
          <div style={{ padding: "14px 16px", borderBottom: "1px solid var(--border)" }} className="label">
            Vos catégories
          </div>
          {cats.map((c, i) => (
            <button
              key={c.id}
              data-cat={c.id}
              className="mrow"
              style={{ animationDelay: `${i * 60}ms`, padding: "12px 16px", background: c.id === cat.id ? "#EEF0FB" : undefined }}
              onClick={() => { state.catSel = c.id; setResult(null); emit(); }}
            >
              <span className="mrow-top">
                <span className="mrow-name">{c.name}</span>
                <span className="mrow-time">{c.count} msg</span>
              </span>
              <span className="mrow-prev" style={{ marginBottom: 0 }}>{c.desc.slice(0, 74)}…</span>
              <span className="mrow-meta">{riskPill(c.risk)}</span>
            </button>
          ))}
        </div>

        <div className="card" key={cat.id} style={{ padding: 22 }} onChangeCapture={() => { state.categoryDirty = true; }}>
          <div className="row-line" style={{ justifyContent: "space-between", marginBottom: 16 }}>
            <div>
              <div className="label">Concepteur de catégorie</div>
              <h2 style={{ fontSize: 20, marginTop: 4 }}>{cat.name}</h2>
            </div>
            <span className="st st-pending">v3 · immuable</span>
          </div>

          <div className="grid two-col" style={{ gridTemplateColumns: "1fr 1fr", gap: 14 }}>
            <div>
              <label className="label" htmlFor="catName">Nom</label>
              <input
                id="catName" className="input" style={{ marginTop: 6 }} defaultValue={cat.name}
                onChange={(e) => { cat.name = e.target.value.trim() || cat.name; }}
                onBlur={() => emit()}
              />
            </div>
            <div>
              <label className="label" htmlFor="catRisk">Risque par défaut</label>
              <select
                id="catRisk" className="select" style={{ marginTop: 6 }} value={cat.risk}
                onChange={(e) => { cat.risk = e.target.value as Category["risk"]; emit(); toast("ok", `Risque par défaut : ${cat.risk}`); }}
              >
                {["Faible", "Moyen", "Élevé", "Critique"].map((l) => <option key={l}>{l}</option>)}
              </select>
            </div>
          </div>

          <div style={{ marginTop: 14 }}>
            <label className="label" htmlFor="catDesc">Description (en langage naturel)</label>
            <textarea
              id="catDesc" className="textarea" style={{ marginTop: 6, minHeight: 74 }} defaultValue={cat.desc}
              onChange={(e) => { cat.desc = e.target.value; }}
            />
          </div>

          <div style={{ marginTop: 14 }}>
            <span className="label">Mots-clés</span>
            <div className="tags-wrap" style={{ marginTop: 8 }}>
              {cat.kw.map((k) => (
                <span className="kw" key={k} data-kw={k}>
                  {k}
                  <button
                    aria-label={`Retirer le mot-clé ${k}`}
                    onClick={() => { cat.kw = cat.kw.filter((x) => x !== k); state.categoryDirty = true; emit(); toast("info", "Mot-clé retiré", k); }}
                  >
                    ×
                  </button>
                </span>
              ))}
            </div>
            <div className="row-line" id="kwWrap" style={{ marginTop: 8, flexWrap: "nowrap", maxWidth: 420 }}>
              <input
                id="kwInput" className="input" placeholder="Nouveau mot-clé + Entrée…" aria-label="Nouveau mot-clé"
                value={kw} onChange={(e) => setKw(e.target.value)}
                onKeyDown={(e) => { if (e.key === "Enter") addKw(); }}
              />
              <button className="btn btn-secondary" id="kwAdd" onClick={addKw}>{I.plus()} ajouter</button>
            </div>
          </div>

          <div className="grid two-col" style={{ gridTemplateColumns: "1fr 1fr", gap: 14, marginTop: 16 }}>
            <div>
              <span className="label">Pièces jointes à analyser</span>
              <div style={{ marginTop: 6 }}>
                {["PDF", "DOCX", "Image scannée"].map((t) => (
                  <label className="check-line" key={t}>
                    <input type="checkbox" checked={cat.attachments.indexOf(t) !== -1} onChange={(e) => { cat.attachments = e.target.checked ? [...cat.attachments, t] : cat.attachments.filter((x) => x !== t); state.categoryDirty = true; emit(); }} />
                    <span>{t}</span>
                  </label>
                ))}
              </div>
            </div>
            <div>
              <span className="label">Exemples</span>
              <label className="check-line">Positifs (un par ligne)<textarea className="textarea" aria-label="Exemples positifs" value={cat.pos.join("\n")} onChange={(e) => { cat.pos = e.target.value.split("\n"); state.categoryDirty = true; emit(); }} /></label>
              <label className="check-line">Négatifs (un par ligne)<textarea className="textarea" aria-label="Exemples négatifs" value={cat.neg.join("\n")} onChange={(e) => { cat.neg = e.target.value.split("\n"); state.categoryDirty = true; emit(); }} /></label>
              <div style={{ marginTop: 6 }}>
                {cat.pos.length ? (
                  <>
                    {cat.pos.map((p) => <div className="ex pos" key={p}><span className="ex-ic">✓</span><span>{p}</span></div>)}
                    {cat.neg.map((n) => <div className="ex neg" key={n}><span className="ex-ic">✕</span><span>{n}</span></div>)}
                  </>
                ) : (
                  <div className="empty-inline" style={{ textAlign: "left", padding: "8px 0" }}>
                    Aucun exemple pour l&apos;instant — corrigez un message depuis la boîte de validation pour en créer.
                  </div>
                )}
              </div>
            </div>
          </div>

          <div style={{ marginTop: 14 }}>
            <span className="label">Actions automatiques</span>
            <div style={{ marginTop: 4 }}>
              <ActLine c={cat} k="label" label="Étiqueter les messages correspondants" />
              <ActLine c={cat} k="assign" label="Assigner à RH" />
              {cat.actions.assign ? <select className="select" aria-label="Responsable RH" value={cat.assignee_id || ""} onChange={(e) => { cat.assignee_id = e.target.value || null; state.categoryDirty = true; emit(); }}><option value="">Choisir le responsable</option>{dashboard.team.filter((m) => m.active && m.role !== "reader").map((m) => <option key={m.id} value={m.user_id}>{m.name}</option>)}</select> : null}
              <ActLine c={cat} k="extract" label="Extraire les données du CV" />
              <ActLine c={cat} k="draft" label="Préparer un brouillon de réponse" />
              <ActLine c={cat} k="notify" label="Notifier l'équipe" />
              <label className="check-line">
                <input type="checkbox" id="act-autosend" checked={cat.actions.autosend} readOnly />
                <span>
                  Auto-envoi sans validation
                  <span className="cl-note">Impossible : la double validation est verrouillée côté serveur.</span>
                </span>
              </label>
            </div>
          </div>

          <div className="row-line" style={{ marginTop: 18, justifyContent: "space-between" }}>
            <button className="btn btn-secondary" id="testCat" onClick={test} disabled={testing}>
              {testing ? <>{spinner(true)} Test en cours…</> : "Tester sur 20 messages"}
            </button>
            <button className="btn btn-primary" id="saveCat" onClick={save}>Enregistrer et reclasser tout l&apos;existant</button>
          </div>

          {result ? (
            <div className="test-result" id="testBox">
              <div className="tr-title">{I.check()} {result.matched} correspondances sur {result.total} messages</div>
              <p>Ces scores doivent être examinés. La précision nécessite un jeu annoté indépendant.</p>
            </div>
          ) : null}
        </div>
      </div>
    </div>
  );
}
