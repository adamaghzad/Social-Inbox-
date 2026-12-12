"use client";
/* Écran 1 — Boîte de validation : liste, conversation, analyse + brouillon IA,
   démo animée en boucle, validation humaine, raccourcis clavier. */

import { useEffect, useRef, useState } from "react";
import {
  state, emit, useTick, findMsg, filteredMessages, pendingCount, touch, clearTouched, REDUCE, refresh, loadMessages, searchMessages,
} from "@/lib/store";
import { api, perform, request, post, reportError } from "@/lib/api";
import type { Message, Risk } from "@/lib/types";
import { I, riskPill, Meter, ChTag, StChip, chLabel, spinner, lcls } from "@/lib/ui";
import { useToast } from "@/components/Toasts";

const FILTERS = [
  { id: "pending", label: "À valider" },
  { id: "eleve", label: "Risque élevé" },
  { id: "critique", label: "Critique" },
  { id: "facture", label: "Facture" },
];

/* ------------------------------------------------------------------ score */
function ScoreNum({ target }: { target: number }) {
  const [v, setV] = useState(REDUCE ? target : 0);
  const [done, setDone] = useState(REDUCE);
  useEffect(() => {
    if (REDUCE) { setV(target); setDone(true); return; }
    const t0 = performance.now();
    let raf = 0;
    const tick = (now: number) => {
      const p = Math.min(1, (now - t0) / 800);
      setV(Math.round(target * (1 - Math.pow(1 - p, 3))));
      if (p < 1) raf = requestAnimationFrame(tick);
      else setDone(true);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [target]);
  return <span id="scoreNum" className={done ? "pop" : ""} aria-label={`Score de risque ${target} sur 100`}>{v}</span>;
}

/* ------------------------------------------------------------- draft text */
function DraftText({ m }: { m: Message }) {
  const [shown, setShown] = useState("");
  useEffect(() => {
    const full = m.draft.text;
    const finish = () => {
      if (m._phase === "typing") { m._phase = "ready"; emit(); }
    };
    if (REDUCE) { setShown(full); const t = setTimeout(finish, 60); return () => clearTimeout(t); }
    let i = 0;
    const iv = window.setInterval(() => {
      i = Math.min(full.length, i + 2);
      setShown(full.slice(0, i));
      if (i >= full.length) {
        window.clearInterval(iv);
        window.setTimeout(finish, 350);
      }
    }, 22);
    return () => window.clearInterval(iv);
  }, [m]);
  return (
    <div className="draft-text" id="draftText">
      {shown}
      {shown.length < m.draft.text.length ? <span className="caret" /> : null}
    </div>
  );
}

/* ------------------------------------------------------------- carte risque */
function RiskCard({ m }: { m: Message }) {
  const a = m.analysis;
  const phase = m._phase;
  if (phase === "skel") {
    return (
      <div className="pcard ai" aria-busy="true">
        <h3><span className="label">Analyse en cours</span>
          <span className="live-chip"><span className="live-dot" />Brouillon IA</span></h3>
        <div className="sk w40" style={{ height: 26, margin: "8px 0 12px" }} />
        <div className="sk w90" style={{ marginBottom: 8 }} />
        <div className="sk w70" style={{ marginBottom: 8 }} />
        <div className="sk w40" />
      </div>
    );
  }
  const slaColor = { faible: "#059669", moyen: "#CA8A04", eleve: "#EA580C", critique: "#DC2626" }[lcls(m.risk)];
  return (
    <div className={phase === "score" ? "pcard ai" : "pcard"}>
      <h3><span className="label">Risque</span>{riskPill(m.risk)}</h3>
      <div className="risk-score">
        <span className="num">
          {phase === "score" ? <ScoreNum target={m.riskScore} /> : m.riskScore}
        </span>
        <span className="den">/ 100</span>
        <Meter risk={m.risk} />
      </div>
      <ul className="reasons">
        {a.reasons.map((r) => <li key={r}>{r}</li>)}
      </ul>
      {a.commitments.length ? (
        <div className="commit">
          <span aria-hidden="true">⚑</span>
          <span>Engagement détecté dans le brouillon : {a.commitments.join(" · ")}</span>
        </div>
      ) : null}
      <div className="sla">
        <div className="sla-top">
          <span>Délai cible {a.sla.target}</span>
          <span>{a.sla.remaining}</span>
        </div>
        <div className="track">
          <div className="fill" style={{ width: `${a.sla.pct}%`, background: slaColor }} />
        </div>
        <div className="need">{I.up()} {a.required}</div>
      </div>
    </div>
  );
}

/* ----------------------------------------------------------- carte brouillon */
function DraftCard({ m }: { m: Message }) {
  const toast = useToast();
  const tick = useTick();
  void tick;
  const [busy, setBusy] = useState<string | null>(null);
  const [justSent, setJustSent] = useState(false);
  const [regen, setRegen] = useState(false);
  const [editVal, setEditVal] = useState<string | null>(null);
  const [templateKey, setTemplateKey] = useState("");
  const [templateValues, setTemplateValues] = useState<Record<string, string[]>>({});
  const phase = m._phase;
  const analyzing = !!phase && phase !== "ready";
  const sent = m.status.indexOf("Envoyé") === 0 || m.status === "Délivré";
  const locked = sent || ["En file d’envoi", "Envoi en cours", "Livraison inconnue"].includes(m.status);
  const crit = m.risk === "Critique";
  const expiredWhatsApp = m.channel === "whatsapp" && !!m.serviceWindowUntil && new Date(m.serviceWindowUntil) <= new Date();
  const selectedTemplate = m.approvedTemplates?.find((t) => t.name + ":" + t.language === templateKey);
  const templateFields = (selectedTemplate?.parts || []).flatMap((part) => {
    const indices = [...part.text.matchAll(/\{\{([1-9]\d*)\}\}/g)].map((match) => Number(match[1]));
    return Array.from({ length: Math.max(0, ...indices) }, (_, index) => ({ kind: part.type.toLowerCase(), index }));
  });

  async function prepareTemplate(template = selectedTemplate, parameters = templateValues) {
    if (!template || busy || locked) return;
    setBusy("template");
    try {
      await api.createTemplateDraft(m.id, template.name, template.language, parameters);
      await refresh();
      toast("warn", "Modèle soumis à validation", "Vérifiez le texte complet. Cette version exige de nouvelles validations.");
    } catch (error) { reportError(error); } finally { setBusy(null); }
  }

  async function approve() {
    if (busy || sent) return;
    setBusy("approve");
    try {
      const res = m.draft.status === "approved" ? { status: "approved" } : await api.approve(m.draft);
      if (res.status === "approved") {
        const template = m.draft.template || (expiredWhatsApp ? m.approvedTemplates?.find((t) => !t.parts && t.text === m.draft.text) : undefined);
        if (expiredWhatsApp && !template) throw new Error("Fenêtre expirée : choisissez un modèle approuvé avant validation.");
        await api.send(m.draft, template);
        toast("ok", "Réponse approuvée — envoi en file", "Le statut sera confirmé par le canal.");
      } else toast("warn", "Seconde validation requise", "Un administrateur distinct doit valider cette version.");
      await refresh();
    } catch (error) { reportError(error); } finally { setBusy(null); }
  }
  async function second() {
    await approve();
  }
  async function doRegen() {
    if (busy || sent) return;
    setBusy("regen"); setRegen(true);
    try {
      await api.createDraft(m.id, { instruction: "Reformulez avec les sources approuvées, sans nouvelle promesse." });
      await refresh(); toast("ok", "Nouveau brouillon généré", "Les validations précédentes sont invalidées.");
    } catch (error) { reportError(error); } finally { setBusy(null); setRegen(false); }
  }
  async function saveEdit() {
    const v = (editVal || "").trim();
    if (!v) { toast("err", "Le brouillon ne peut pas être vide"); return; }
    await perform(async () => {
      await api.createDraft(m.id, { text: v });
      state.editingDraft = false; setEditVal(null); await refresh();
      toast("warn", "Brouillon modifié", "Toutes les validations précédentes ont été annulées.");
    });
  }
  async function reject() {
    if (sent) return;
    await perform(async () => { await api.reject(m.id); await refresh(); toast("warn", "Brouillon rejeté", "Aucun envoi autorisé pour cette version."); });
  }

  const head = (
    <div className="draft-head">
      <span className="label">{m.draft.origin === "manual" ? "Brouillon rédigé par l’équipe" : "Brouillon proposé par l’IA"}</span>
      {analyzing ? <span className="live-chip"><span className="live-dot" />Brouillon IA</span> : null}
      {!analyzing ? <span className="conf">{m.draft.origin === "manual" ? "Manuel" : `${m.draft.confidence} %`}</span> : null}
    </div>
  );

  if (phase === "skel" || phase === "score") {
    return (
      <div className="pcard ai" aria-busy="true">
        {head}
        <div className="sk w90" style={{ marginBottom: 8 }} />
        <div className="sk w90" style={{ marginBottom: 8 }} />
        <div className="sk w70" style={{ marginBottom: 8 }} />
        <div className="sk w40" />
      </div>
    );
  }

  if (state.editingDraft) {
    return (
      <div className="pcard" key="editor">
        {head}
        <label className="sr" htmlFor="draftEdit">Éditer le brouillon</label>
        <textarea
          id="draftEdit"
          className="textarea"
          style={{ minHeight: 130 }}
          value={editVal ?? m.draft.text}
          onChange={(e) => setEditVal(e.target.value)}
          autoFocus
        />
        <div className="draft-actions">
          <button className="btn btn-primary btn-sm" data-act="save-draft" onClick={saveEdit}>Enregistrer</button>
          <button className="btn btn-secondary btn-sm" onClick={() => { setEditVal(m.draft.text); state.editingDraft = false; emit(); }}>Annuler</button>
        </div>
      </div>
    );
  }

  let primary: React.ReactNode;
  if (justSent) {
    primary = (
      <button className="btn btn-primary btn-block succ" disabled>
        {I.bigCheck()} Envoyé
      </button>
    );
  } else if (busy === "approve" || busy === "second") {
    primary = (
      <button className="btn btn-primary btn-block" disabled>
        {spinner()} Validation en cours…
      </button>
    );
  } else if (sent) {
    primary = <button className="btn btn-primary btn-block" disabled>{I.okbtn()} {m.status}</button>;
  } else if (crit) {
    primary = <button className="btn btn-primary btn-block" id="approveBtn" disabled={locked || !m.draft.id || !!m.draft.missing?.length} onClick={second}>{m.draft.status === "awaiting_second" ? "Donner la 2e validation" : "Valider cette version"}</button>;
  } else {
    primary = <button className="btn btn-primary btn-block" id="approveBtn" disabled={!m.draft.id || !!m.draft.missing?.length || m.status.includes("file") || m.status === "Envoi en cours" || m.status === "Livraison inconnue"} onClick={approve}>{I.okbtn()} Approuver et envoyer</button>;
  }

  const body = phase === "typing"
    ? <DraftText m={m} />
    : regen
      ? (
        <div className="draft-text" aria-busy="true">
          <div className="sk w90" style={{ marginBottom: 8 }} />
          <div className="sk w70" style={{ marginBottom: 8 }} />
          <div className="sk w40" />
        </div>
      )
      : <div className="draft-text" id="draftText">{m.draft.text}</div>;

  return (
    <div className={phase === "typing" ? "pcard ai" : "pcard"}>
      {head}
      {body}
      {expiredWhatsApp ? <div className="callout">
        <label>Modèle WhatsApp approuvé<select className="select" aria-label="Modèle WhatsApp approuvé" value={templateKey} disabled={locked || !!busy} onChange={(e) => {
          setTemplateKey(e.target.value); setTemplateValues({});
          const template = m.approvedTemplates?.find((t) => t.name + ":" + t.language === e.target.value);
          if (template && !(template.parts || []).some((part) => part.text.includes("{{"))) void prepareTemplate(template, {});
        }}><option value="">Choisir un modèle</option>{m.approvedTemplates?.map((t) => <option key={t.name+":"+t.language} value={t.name+":"+t.language}>{t.name} ({t.language})</option>)}</select></label>
        {templateFields.map(({ kind, index }) => <label key={kind+index}>{kind === "header" ? "En-tête" : "Corps"} — variable {index+1}
          <input className="input" aria-label={`${kind === "header" ? "En-tête" : "Corps"} — variable ${index+1}`} maxLength={1000} disabled={locked || !!busy} value={templateValues[kind]?.[index] || ""} onChange={(e) => setTemplateValues((previous) => {
            const values = [...(previous[kind] || [])]; values[index] = e.target.value;
            return { ...previous, [kind]: values };
          })} />
        </label>)}
        {templateFields.length ? <button className="btn btn-secondary btn-sm" disabled={locked || !!busy || templateFields.some(({ kind, index }) => !templateValues[kind]?.[index]?.trim())} onClick={() => { void prepareTemplate(); }}>Préparer le brouillon du modèle</button> : null}
        {!m.approvedTemplates?.length ? "Aucun modèle synchronisé. Contactez un administrateur." : null}
      </div> : null}
      {m.draft.missing?.length ? <div className="callout">Information manquante : {m.draft.missing.join(" · ")}. Complétez le brouillon avant validation.</div> : null}
      <div className="sources">
        {m.draft.sources.map((s) => <span className="src" key={s}>📄 {s}</span>)}
      </div>
      {analyzing ? (
        <div className="draft-actions">
          <button className="btn btn-primary btn-block" disabled>Analyse en cours…</button>
          <button className="btn btn-secondary" disabled>Modifier</button>
          <button className="btn btn-secondary" disabled>Régénérer</button>
          <button className="btn btn-danger btn-block" disabled>Rejeter le brouillon</button>
        </div>
      ) : (
        <div className="draft-actions">
          {primary}
          <button className="btn btn-secondary" disabled={locked || busy === "regen"} onClick={() => { setEditVal(m.draft.text); state.editingDraft = true; emit(); }}>
            {I.edit()} Modifier
          </button>
          <button className="btn btn-secondary" disabled={locked || !!busy} onClick={doRegen}>
            {I.replay()} Régénérer
          </button>
          <button className="btn btn-danger btn-block" disabled={locked} onClick={reject}>Rejeter le brouillon</button>
        </div>
      )}
    </div>
  );
}

/* --------------------------------------------------------- panneau analyse */
function Panel({ m }: { m: Message }) {
  const wa = m.channel === "whatsapp"
    ? <div className="wa-win">⏱ Fenêtre de service WhatsApp : {m.serviceWindowUntil && new Date(m.serviceWindowUntil) > new Date() ? `jusqu’au ${new Date(m.serviceWindowUntil).toLocaleString("fr-FR")}` : "expirée — modèle approuvé requis"}</div>
    : null;
  return (
    <>
      <RiskCard m={m} />
      <div className="pcard">
        <h3><span className="label">Classification</span></h3>
        <div className="tags-wrap">
          {m.tags.map((t) => (
            <span className="tag-cat" key={t.label}>{t.label}<span className="pc">{t.score} %</span></span>
          ))}
          <span className="tag-cat">{m.category}<span className="pc">auto</span></span>
        </div>
      </div>
      <DraftCard m={m} />
      <div className="panel-foot">
        <strong>Rien n&apos;est envoyé sans validation.</strong>
        {wa}
      </div>
    </>
  );
}

/* ------------------------------------------------------------ conversation */
function Conv({ m }: { m: Message }) {
  const toast = useToast();
  const bodyRef = useRef<HTMLDivElement>(null);
  const replyRef = useRef<HTMLTextAreaElement>(null);
  const [escalated, setEscalated] = useState(false);
  const [history, setHistory] = useState<Message[]>([]);

  useEffect(() => {
    const controller = new AbortController();
    if (!m.conversation_id) { setHistory([]); return; }
    void request<Message[]>(`/conversations/${m.conversation_id}/messages`, { signal: controller.signal }).then(setHistory).catch((error) => { if (error.name !== "AbortError") reportError(error); });
    return () => controller.abort();
  }, [m.id, m.conversation_id, state.messages]);

  useEffect(() => {
    if (bodyRef.current) bodyRef.current.scrollTop = 0;
    setEscalated(false);
  }, [m.id]);

  const banner = m.risk === "Critique" ? (
    <div className="banner critique">
      <span aria-hidden="true">⚠</span>
      <span>Risque critique : double validation obligatoire (manager + 2e approbateur). Aucun envoi automatique possible.</span>
    </div>
  ) : m.risk === "Élevé" ? (
    <div className="banner eleve">
      <span aria-hidden="true">⚠</span>
      <span>Risque élevé : validation par un agent expérimenté obligatoire avant tout envoi.</span>
    </div>
  ) : null;

  const outs = m.outgoing.map((o, i) => (
    <div className="bubble out" key={i}>{o}<div className="b-time">Vous · envoyé</div></div>
  ));

  const needValidation = ["À valider", "2e validation requise", "Escaladé"].includes(m.status) && m.risk !== "Faible";

  async function manualSend() {
    const val = (replyRef.current?.value || "").trim();
    if (!val) { toast("warn", "Écrivez d'abord une réponse"); return; }
    await perform(async () => { await api.createDraft(m.id, { text: val }); await refresh(); if (replyRef.current) replyRef.current.value = ""; toast("ok", "Réponse soumise à validation", "Utilisez le bouton d’approbation pour autoriser l’envoi."); });
  }

  return (
    <>
      <div className="conv-head">
        <div className="who">
          <h2>{m.sender}</h2>
          <div className="meta">
            <ChTag ch={m.channel} />
            <span>{m.contact}</span>
            {m.order ? <span>· {m.order}</span> : null}
            <StChip m={m} />
          </div>
        </div>
        <div className="acts">
          <button className="btn btn-secondary btn-sm" onClick={() => { void perform(async () => { await post(`/messages/${m.id}/assign`); await refresh(); toast("ok", "Conversation assignée à votre compte"); }); }}>
            Assigner
          </button>
          <button
            className="btn btn-secondary btn-sm"
            onClick={() => {
              void perform(async () => { await api.escalate(m.id); setEscalated(true); await refresh(); toast("warn", "Message escaladé", "Notification enregistrée."); });
            }}
          >
            Escalader
          </button>
        </div>
      </div>

      <div className="conv-body" ref={bodyRef}>
        {banner}
        {history.filter((previous) => previous.id !== m.id).map((previous) => <div key={previous.id}>
          <div className="bubble">{previous.text}<div className="b-time">{previous.sender} · {previous.time}</div></div>
          {previous.outgoing.map((text, index) => <div key={index} className="bubble out">{text}<div className="b-time">Réponse envoyée</div></div>)}
        </div>)}
        <div className="bubble">
          {m.text.split("\n").map((line, i) => (
            <span key={i}>{line}{i < m.text.split("\n").length - 1 ? <br /> : null}</span>
          ))}
          <div className="b-time">{m.time} · {chLabel(m.channel)}</div>
        </div>
        {m.attachments.map((a) => (
          a.type === "photo" ? (
            <div className="att" key={a.name}>
              <div className="att-ic photo" aria-hidden="true">IMG</div>
              <div style={{ minWidth: 0 }}>
                <button className="att-name btn-ghost" disabled={a.av_status !== "clean"} onClick={() => { void perform(async () => { const res = await request<{ url: string }>(`/attachments/${a.id}/url?preview=true`); window.open(res.url, "_blank", "noopener,noreferrer"); }); }}>{a.name}</button>
                <div className="att-meta">{a.meta}</div>
                <span className="att-scan">{a.av_status === "clean" ? I.check() : "⚠"}Antivirus : {a.av_status}</span>
              </div>
            </div>
          ) : (
            <div className="att" key={a.name}>
              <div className="att-ic" aria-hidden="true">PDF</div>
              <div style={{ minWidth: 0 }}>
                <button className="att-name btn-ghost" disabled={a.av_status !== "clean"} onClick={() => { void perform(async () => { const res = await request<{ url: string }>(`/attachments/${a.id}/url`); window.open(res.url, "_blank", "noopener,noreferrer"); }); }}>{a.name}</button>
                <div className="att-meta">{a.meta}</div>
                <span className="att-scan">{a.av_status === "clean" ? I.check() : "⚠"}Antivirus : {a.av_status}</span>
                {a.extracted ? (
                  <div className="att-ext"><strong>Texte extrait :</strong> {a.extracted}</div>
                ) : null}
              </div>
            </div>
          )
        ))}
        {outs}
        {escalated ? null : null}
      </div>

      <div className="reply" key={`reply-${m.id}`}>
        <label className="label" htmlFor="manualReply">Réponse manuelle</label>
        <textarea
          id="manualReply"
          ref={replyRef}
          className="textarea"
          style={{ marginTop: 6 }}
          placeholder="Écrire une réponse… (les liens suspects restent en texte brut)"
        />
        <div className="reply-bar">
          <label className="btn btn-ghost btn-sm">{I.clip()} Ajouter une pièce au dossier
            <input type="file" className="sr" onChange={(e) => { const file = e.target.files?.[0]; if (file) void perform(async () => { const body = new FormData(); body.append("file", file); await request(`/messages/${m.id}/attachments`, { method: "POST", body }); await refresh(); toast("ok", "Pièce analysée et ajoutée au dossier"); }); e.target.value = ""; }} />
          </label>
          <div className="row-line">
            <span className="reply-hint">
              Validation humaine obligatoire · niveau {m.risk}
            </span>
            <button className="btn btn-primary btn-sm" onClick={manualSend}>{I.send()} Soumettre à validation</button>
          </div>
        </div>
      </div>
    </>
  );
}

/* ================================================================= PAGE */
export default function InboxPage() {
  useTick();
  const toast = useToast();
  const convRef = useRef<HTMLElement>(null);
  const panelRef = useRef<HTMLElement>(null);
  const lastSel = useRef<string | null>(null);
  const [help, setHelp] = useState(false);

  const list = filteredMessages();
  const sel = findMsg(state.selectedId) || list[0];

  /* ---- entrée des panneaux au changement de sélection ---- */
  useEffect(() => {
    const id = sel ? sel.id : null;
    if (lastSel.current !== id) {
      lastSel.current = id;
      [convRef.current, panelRef.current].forEach((p) => {
        if (!p) return;
        p.classList.remove("pane-enter");
        void p.offsetWidth;
        p.classList.add("pane-enter");
      });
    }
  });

  /* ---- raccourcis clavier ---- */
  useEffect(() => {
    const h = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement | null;
      const typing = !!t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.tagName === "SELECT" || t.isContentEditable);
      if (e.key === "Escape") { setHelp(false); return; }
      if (typing) return;
      if (e.key === "?") { e.preventDefault(); setHelp(true); return; }
      const list = filteredMessages();
      const idx = list.findIndex((m) => m.id === state.selectedId);
      const select = (id: string) => {
        state.selectedId = id;
        state.editingDraft = false;
        emit();
        requestAnimationFrame(() => {
          const row = document.querySelector(`.mrow[data-id="${id}"]`);
          if (row && row.scrollIntoView) row.scrollIntoView({ block: "nearest" });
        });
      };
      if (e.key === "j" || e.key === "J" || e.key === "ArrowDown") {
        e.preventDefault();
        if (list.length) select(list[Math.min(list.length - 1, idx + 1)].id);
      } else if (e.key === "k" || e.key === "K" || e.key === "ArrowUp") {
        e.preventDefault();
        if (list.length) select(list[Math.max(0, idx - 1)].id);
      } else if (e.key === "a" || e.key === "A") {
        const m = findMsg(state.selectedId);
        if (!m) return;
        if (m.risk === "Critique") {
          toast("err", "Validation requise : manager + 2e approbateur distinct", "Un agent seul ne peut jamais approuver un message Critique.");
          return;
        }
        if (m.status.indexOf("Envoyé") === 0) { toast("info", "Ce message est déjà envoyé"); return; }
        const btn = document.getElementById("approveBtn") as HTMLButtonElement | null;
        if (btn && !btn.disabled) btn.click();
      } else if (e.key === "e" || e.key === "E") {
        const m = findMsg(state.selectedId);
        if (!m) return;
        if (m._phase && m._phase !== "ready") { toast("info", "Analyse en cours — patientez"); return; }
        if (m.status.indexOf("Envoyé") === 0) { toast("info", "Message déjà envoyé"); return; }
        state.editingDraft = true;
        emit();
      } else if (e.key === "r" || e.key === "R") {
        const m = findMsg(state.selectedId);
        if (!m) return;
        if (m.status.indexOf("Envoyé") === 0) { toast("info", "Message déjà envoyé"); return; }
        void perform(async () => { await api.reject(m.id); await refresh(); toast("warn", "Brouillon rejeté", "Rien n’a été envoyé."); });
      }
    };
    document.addEventListener("keydown", h);
    return () => document.removeEventListener("keydown", h);
  }, [toast]);

  const pending = pendingCount();

  return (
    <div className="inbox">
      <section className="pane-list" aria-label="Liste des messages">
        <div className="list-head">
          <div>
            <h1>Boîte de validation</h1>
            <div className="sub" id="inboxSub">{pending} à valider · mis à jour en direct</div>
          </div>
          <div className="row-line">
            <button className="btn btn-ghost btn-sm" id="helpBtn" aria-label="Afficher l'aide clavier (?)" onClick={() => setHelp(true)}>
              ?
            </button>
            <button
              className="btn btn-secondary btn-sm"
              id="replayBtn"
              aria-label="Actualiser les messages"
              onClick={() => { void perform(refresh); }}
            >
              {I.replay()} Actualiser
            </button>
          </div>
        </div>

        <div className="search-wrap">
          <div className="search">
            {I.search()}
            <input
              className="input"
              type="search"
              id="inboxSearch" placeholder="Rechercher un expéditeur, un texte…"
              aria-label="Rechercher un message"
              value={state.q}
              onChange={(e) => { state.q = e.target.value; clearTouched(); searchMessages(); emit(); }}
            />
          </div>
        </div>

        <div className="chips-row" role="group" aria-label="Filtres">
          {FILTERS.map((f) => (
            <button
              key={f.id}
              data-f={f.id}
              className={`chip${state.filter === f.id ? " on" : ""}`}
              aria-pressed={state.filter === f.id}
              onClick={() => {
                state.filter = f.id;
                void perform(() => loadMessages(0));
                clearTouched();
                emit();
              }}
            >
              {f.label}
            </button>
          ))}
        </div>

        <div className="rows stagger" id="msgRows" role="list">
          {list.length ? list.map((m, i) => (
            <button
              key={m.id}
              className={`mrow rc-${lcls(m.risk)}${m.id === state.selectedId ? " on" : ""}${m._phase ? " enter flash" : ""}`}
              data-id={m.id}
              role="listitem"
              style={{ animationDelay: `${Math.min(i * 60, 420)}ms` }}
              onClick={() => { state.selectedId = m.id; state.editingDraft = false; emit(); }}
            >
              <span className="mrow-top">
                <span className="mrow-name">{m.sender}</span>
                <span className="mrow-time">{m.time}</span>
              </span>
              <span className="mrow-prev">{m.preview}</span>
              <span className="mrow-meta">
                <ChTag ch={m.channel} />
                <span className="cat">{m.category}</span>
                {riskPill(m.risk)}
                <StChip m={m} />
              </span>
            </button>
          )) : (
            <div className="empty">
              <div className="big">Aucun message</div>
              Réglage trop strict — changez de filtre ou videz la recherche.
            </div>
          )}
        </div>
        <div className="row-line" style={{ padding: "8px 14px", justifyContent: "space-between" }}>
          <button className="btn btn-ghost btn-sm" disabled={state.messagesLoading || state.messageOffset === 0} onClick={() => { void perform(() => loadMessages(state.messageOffset-state.messageLimit)); }}>Précédent</button>
          <span className="muted" aria-live="polite">{state.messagesLoading ? "Chargement…" : `${state.messageOffset+ (state.messageTotal ? 1 : 0)}–${Math.min(state.messageOffset+state.messageLimit,state.messageTotal)} / ${state.messageTotal}`}</span>
          <button className="btn btn-ghost btn-sm" disabled={state.messagesLoading || state.messageOffset+state.messageLimit >= state.messageTotal} onClick={() => { void perform(() => loadMessages(state.messageOffset+state.messageLimit)); }}>Suivant</button>
        </div>
      </section>

      <section className="pane-conv" id="paneConv" ref={convRef} aria-label="Conversation">
        {sel ? <Conv m={sel} /> : (
          <div className="empty" style={{ margin: "auto" }}>
            <div className="big">Aucune conversation sélectionnée</div>
            Sélectionnez un message dans la liste.
          </div>
        )}
      </section>

      <aside className="pane-panel" id="panePanel" ref={panelRef} aria-label="Analyse et brouillon">
        {sel ? <Panel m={sel} /> : <div className="empty" style={{ margin: "auto" }}>L&apos;analyse apparaîtra ici.</div>}
      </aside>

      {help ? (
        <div className="overlay" onClick={(e) => { if (e.target === e.currentTarget) setHelp(false); }}>
          <div className="dialog" role="dialog" aria-modal="true" aria-labelledby="helpTitle">
            <h2 id="helpTitle">Raccourcis clavier</h2>
            <p className="sub">Disponibles dans la boîte de validation. Échap pour fermer.</p>
            <ul className="kbd-list">
              <li><span>Message suivant</span><span><kbd>J</kbd> <kbd>↓</kbd></span></li>
              <li><span>Message précédent</span><span><kbd>K</kbd> <kbd>↑</kbd></span></li>
              <li><span>Approuver et envoyer</span><span><kbd>A</kbd></span></li>
              <li><span>Modifier le brouillon</span><span><kbd>E</kbd></span></li>
              <li><span>Rejeter le brouillon</span><span><kbd>R</kbd></span></li>
              <li><span>Afficher cette aide</span><span><kbd>?</kbd></span></li>
            </ul>
            <div className="dialog-foot">
              <button className="btn btn-primary" onClick={() => setHelp(false)}>Compris</button>
            </div>
          </div>
        </div>
      ) : null}
    </div>
  );
}
