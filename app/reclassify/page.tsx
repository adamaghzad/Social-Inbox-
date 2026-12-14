"use client";
/* Écran 5 — Reclassement : progression live, pipeline3 étapes, sûr/à vérifier/rejetés,
   décision Oui/Non, application réversible, annulation. */

import { useEffect, useRef, useState } from "react";
import { reclass, state, emit, useTick, refresh, applyJob as updateJob, type CheckRow } from "@/lib/store";
import { post, perform, type RemoteJob } from "@/lib/api";
import { I, spinner } from "@/lib/ui";
import { useToast } from "@/components/Toasts";

function stepsHTML(phase: string, progress: number) {
  const s1 = progress > 0 ? "done" : "";
  const s2 = phase === "running" ? "active" : progress >= 1 ? "done" : "";
  const s3 = phase === "applied" ? "done" : progress >= 1 ? "active" : "";
  const ic = (s: string) => (s === "done" ? "✓" : s === "active" ? "•" : "–");
  return (
    <>
      <div className={`step ${s1}`}><span className="s-ic">{ic(s1)}</span>Présélection terminée</div>
      <div className={`step ${s2}`}><span className="s-ic">{ic(s2)}</span>
        {s2 === "done" ? "Confirmation IA terminée" : "Confirmation IA en cours"}
      </div>
      <div className={`step ${s3}`}><span className="s-ic">{ic(s3)}</span>
        {s3 === "done" ? "Résultats appliqués" : "Validation humaine en attente"}
      </div>
    </>
  );
}

export default function ReclassifyPage() {
  useTick();
  const toast = useToast();
  const job = state.job;
  const counts = reclass.counts;
  const running = job.phase === "running";
  const doneish = job.phase === "done" || job.phase === "applied";
  const started = useRef(false);
  const [applying, setApplying] = useState(false);

  async function startJob() {
    if (job.phase === "running") return;
    await perform(async () => {
      const category = state.categories.find((c) => c.id === state.catSel) || state.categories[0];
      if (!category) { toast("warn", "Créez une catégorie d’abord"); return; }
      const res = await post<{ id: string }>(`/categories/${category.id}/reclassify`); reclass.jobId = res.id;
      await refresh(); toast("ok", "Reclassement lancé", "Progression persistée et diffusée en temps réel.");
    });
  }

  useEffect(() => {
    if (job.phase === "idle" && job.auto && !started.current) {
      started.current = true;
      startJob();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function undoJob() {
    if (!reclass.jobId) return;
    await perform(async () => { const res = await post<RemoteJob>(`/jobs/${reclass.jobId}/cancel`); updateJob(res); await refresh(); toast("warn", "Reclassement annulé", `${res.rollback_conflicts} conflits conservés pour vérification.`); });
  }

  async function applyJob() {
    if (job.phase !== "done" || applying) return;
    setApplying(true);
    await perform(async () => { const res = await post<RemoteJob>(`/jobs/${reclass.jobId}/apply`); updateJob(res); await refresh(); toast("ok", "Reclassement appliqué", `${res.conflicts} conflits conservés — aucun ancien message envoyé.`); });
    setApplying(false);
  }

  function verdict(row: CheckRow, v: string) {
    if (row.verdict) return;
    void perform(async () => { const res = await post<RemoteJob>(`/jobs/${reclass.jobId}/review`, { decisions: [{ id: row.id, accept: v === "oui" }] }); updateJob(res); toast("ok", "Décision enregistrée", row.from); });
  }

  const tab = state.reclassTab;
  const pct = Math.round(job.progress * 100);

  return (
    <div className="page stagger">
      <div className="page-head">
        <div>
          <h1>Reclassement</h1>
          <div className="sub">
            Catégorie <strong>{reclass.category || "à sélectionner"}</strong> · job <code>{reclass.jobId || "aucun"}</code> · {reclass.total} messages de l&apos;historique
          </div>
        </div>
        {job.phase === "idle" && !job.auto ? (
          <button className="btn btn-primary" id="launchJob" onClick={startJob}>Lancer le reclassement</button>
        ) : null}
      </div>
      {reclass.error ? <div className="callout" role="alert">Analyse interrompue : {reclass.error}. La progression est conservée.</div> : null}

      <div className="card progress-card" style={{ marginBottom: 20 }}>
        <div className="progress-top">
          <div>
            <div className="label">Progression</div>
            <div className="p-count" id="jobCount">
              {job.count.toLocaleString("fr-FR")} / {reclass.total.toLocaleString("fr-FR")} messages analysés
            </div>
          </div>
          <div style={{ textAlign: "right" }}>
            <div className="label">État</div>
            <div style={{ fontWeight: 700, marginTop: 4 }}>
              {job.phase === "idle" ? "En attente"
                : running ? "Confirmation IA en cours…"
                : job.phase === "applied" ? "Appliqué"
                : "Prêt — validation humaine"}
            </div>
          </div>
        </div>
        <div className="track-lg">
          <div className={`fill-lg${running ? " running" : ""}`} id="jobBar" style={{ width: `${pct}%` }} />
        </div>
        <div className="steps" id="jobSteps">{stepsHTML(job.phase, job.progress)}</div>
        <div className="undo-note">
          <span>Tout changement est annulable depuis l&apos;historique.</span>
          <button className="btn btn-ghost btn-sm" id="undoJob" onClick={undoJob}>Annuler</button>
        </div>
      </div>

      <div className="tabs" role="tablist">
        {[
          { id: "sure", label: "Sûrs", n: counts.sure },
          { id: "check", label: "À vérifier", n: counts.check },
          { id: "rejected", label: "Rejetés", n: counts.rejected },
        ].map((t) => (
          <button
            key={t.id}
            data-verdict={t.id}
            className={`tab${tab === t.id ? " on" : ""}`}
            role="tab"
            aria-selected={tab === t.id}
            onClick={() => { state.reclassTab = t.id; emit(); }}
          >
            {t.label}
            <span className="tb-cnt">{t.n.toLocaleString("fr-FR")}</span>
          </button>
        ))}
      </div>

      <div className="tbl-wrap">
        <table className="tbl">
          <thead>
            <tr>
              {tab === "rejected" ? (
                <><th>Expéditeur</th><th>Extrait</th><th>Ancienne catégorie</th><th>Score</th><th>Motif</th></>
              ) : (
                <>
                  <th>Expéditeur</th><th>Extrait</th><th>Ancienne catégorie</th><th>Nouvelle</th><th>Score</th>
                  <th style={{ textAlign: "right" }}>{tab === "check" ? "Décision" : "Statut"}</th>
                </>
              )}
            </tr>
          </thead>
          <tbody>
            {tab === "sure" && reclass.tabs.sure.map((r) => (
              <tr key={r.id}>
                <td className="cell-main">{r.from}</td>
                <td style={{ color: "var(--muted)" }}>{r.excerpt}</td>
                <td><span className="st st-neutral">{r.old}</span></td>
                <td><span className="cat">{reclass.category}</span></td>
                <td className="num">{r.score.toFixed(2)}</td>
                <td style={{ textAlign: "right" }}><span className="st st-sent">{I.check()}Sûr</span></td>
              </tr>
            ))}
            {tab === "check" && reclass.tabs.check.map((r) => (
              <tr key={r.id} data-id={r.id}>
                <td className="cell-main">{r.from}</td>
                <td style={{ color: "var(--muted)" }}>{r.excerpt}</td>
                <td><span className="st st-neutral">{r.old}</span></td>
                <td><span className="cat">{reclass.category}</span></td>
                <td className="num">{r.score.toFixed(2)}</td>
                <td style={{ textAlign: "right" }}>
                  {r.verdict === "oui" ? <span className="st st-sent">{I.check()}Confirmé</span>
                    : r.verdict === "non" ? <span className="st st-rejected">{I.x()}Rejeté</span>
                    : (
                      <div className="acts">
                        <button className="btn btn-secondary btn-sm" data-to="sure" onClick={() => verdict(r, "oui")}>Oui</button>
                        <button className="btn btn-danger btn-sm" data-to="check" onClick={() => verdict(r, "non")}>Non</button>
                      </div>
                    )}
                </td>
              </tr>
            ))}
            {tab === "rejected" && reclass.tabs.rejected.map((r) => (
              <tr key={r.id}>
                <td className="cell-main">{r.from}</td>
                <td style={{ color: "var(--muted)" }}>{r.excerpt}</td>
                <td><span className="st st-neutral">{r.old}</span></td>
                <td className="num">{r.score.toFixed(2)}</td>
                <td style={{ color: "var(--muted)" }}>{r.why}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {doneish || running ? (
        <div className="row-line" style={{ marginTop: 16, justifyContent: "space-between" }}>
          <span className="muted" style={{ fontSize: 12.5 }}>
            Les rejets ne sont jamais appliqués — ils restent dans leur catégorie d&apos;origine.
          </span>
          <button className="btn btn-primary" id="applyBtn" disabled={job.phase !== "done" || applying} onClick={applyJob}>
            {applying ? <>{spinner()} Application…</>
              : job.phase === "applied" ? <>{I.check()} Appliqué</>
              : `Appliquer les ${counts.sure} résultats sûrs`}
          </button>
        </div>
      ) : null}
    </div>
  );
}
