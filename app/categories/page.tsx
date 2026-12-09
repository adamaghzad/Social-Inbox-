"use client";
/* Écran 4 — Catégories : liste + concepteur en langage naturel, test, reclassement. */

import { useState } from "react";
import { useRouter } from "next/navigation";
import { state, emit, useTick } from "@/lib/store";
import { mockApi } from "@/lib/mockApi";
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
          c.actions[k] = e.target.checked; emit();
          toast("ok", "Action mise à jour", e.target.checked ? "activée" : "désactivée");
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
  const [result, setResult] = useState<{ correct: number; total: number } | null>(null);

  function addKw() {
    const v = kw.trim().toLowerCase();
    if (!v) return;
    if (cat.kw.indexOf(v) !== -1) { toast("info", "Mot-clé déjà présent", v); setKw(""); return; }
    cat.kw.push(v); setKw(""); emit();
    toast("ok", "Mot-clé ajouté", v);
  }

  async function test() {
    setTesting(true);
    const res = await mockApi.testCategory(cat.id, 20);
    setTesting(false);
    setResult({ correct: res.correct, total: res.total });
    toast("ok", "Test terminé", "18 / 20 — la catégorie est prête à être appliquée.");
  }

  function save() {
    state.job = { phase: "idle", auto: true, progress: 0, count: 0, applied: false };
    state.reclassTab = "sure";
    emit();
    toast("ok", "Catégorie enregistrée (v4)", "Reclassement de l'historique lancé en tâche de fond.");
    router.push("/reclassify");
  }

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>Catégories</h1>
          <div className="sub">Décrivez la catégorie en français courant — le système l&apos;applique et reclassifie l&apos;historique.</div>
        </div>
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

        <div className="card" style={{ padding: 22 }}>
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
                    onClick={() => { cat.kw = cat.kw.filter((x) => x !== k); emit(); toast("info", "Mot-clé retiré", k); }}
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
                    <input type="checkbox" defaultChecked={cat.attachments.indexOf(t) !== -1} />
                    <span>{t}</span>
                  </label>
                ))}
              </div>
            </div>
            <div>
              <span className="label">Exemples</span>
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
              <div className="tr-title">{I.check()} {result.correct} sur {result.total} correctement classés</div>
              <ul>
                <li>Message #4412 — classé <strong>Vente</strong> au lieu de Demande de stage (score 0,58)</li>
                <li>Message #4501 — classé <strong>Question</strong> au lieu de Demande de stage (score 0,55)</li>
                <li>18 reclassés immédiatement · 2 envoyés à la vérification humaine</li>
              </ul>
            </div>
          ) : null}
        </div>
      </div>
    </div>
  );
}
