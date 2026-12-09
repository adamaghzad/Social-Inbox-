"use client";
/* Écran 1 — Boîte de validation : liste, conversation, analyse + brouillon IA,
   démo animée en boucle, validation humaine, raccourcis clavier. */

import { useEffect, useRef, useState } from "react";
import {
  state, emit, useTick, findMsg, filteredMessages, pendingCount, touch, clearTouched, REDUCE,
} from "@/lib/store";
import { mockApi } from "@/lib/mockApi";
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
  const phase = m._phase;
  const analyzing = !!phase && phase !== "ready";
  const sent = m.status.indexOf("Envoyé") === 0;
  const crit = m.risk === "Critique";

  async function approve() {
    if (busy || sent) return;
    if (crit) return second();
    setBusy("approve");
    const res = await mockApi.approveDraft(m.id);
    setBusy(null);
    if (!res.ok) { toast("err", "Échec de l'envoi", "Relancez la validation."); return; }
    m.status = `Envoyé sur ${chLabel(m.channel)}`;
    touch(m); emit();
    setJustSent(true);
    toast("ok", `Réponse approuvée et envoyée sur ${chLabel(m.channel)}`, "Entrée d'audit écrite — version du brouillon v1.");
    window.setTimeout(() => setJustSent(false), 1700);
  }
  async function second() {
    if (busy) return;
    setBusy("second");
    await mockApi.requestSecondApproval(m.id);
    setBusy(null);
    m.status = "2e validation requise";
    touch(m); emit();
    toast("warn", "2e validation demandée", "Fatima N. (agent senior) et Amine K. (admin) doivent valider — jamais la même personne deux fois.");
  }
  async function doRegen() {
    if (busy || sent) return;
    setBusy("regen"); setRegen(true);
    await mockApi.regenerateDraft(m.id);
    const t = m.draft.text; m.draft.text = m.draft.alt; m.draft.alt = t;
    m.draft.confidence = Math.max(60, m.draft.confidence - 3);
    setBusy(null); setRegen(false); emit();
    toast("ok", "Nouveau brouillon généré", `Confiance ${m.draft.confidence} % · sources inchangées.`);
  }
  function saveEdit() {
    const v = (editVal || "").trim();
    if (!v) { toast("err", "Le brouillon ne peut pas être vide"); return; }
    m.draft.text = v;
    state.editingDraft = false;
    setEditVal(null); emit();
    toast("warn", "Brouillon modifié", "Toutes les validations précédentes ont été annulées.");
  }
  function reject() {
    if (sent) return;
    m.status = "Rejeté"; touch(m); emit();
    toast("err", "Brouillon rejeté", "Le message reste en historique — retour possible depuis l'audit.");
  }

  const head = (
    <div className="draft-head">
      <span className="label">Brouillon proposé par l&apos;IA</span>
      {analyzing ? <span className="live-chip"><span className="live-dot" />Brouillon IA</span> : null}
      {!analyzing ? <span className="conf">{m.draft.confidence} %</span> : null}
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
    primary = <button className="btn btn-primary btn-block" id="approveBtn" onClick={second}>Demander une 2e validation</button>;
  } else {
    primary = <button className="btn btn-primary btn-block" id="approveBtn" onClick={approve}>{I.okbtn()} Approuver et envoyer</button>;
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
          <button className="btn btn-secondary" disabled={sent || busy === "regen"} onClick={() => { setEditVal(m.draft.text); state.editingDraft = true; emit(); }}>
            {I.edit()} Modifier
          </button>
          <button className="btn btn-secondary" disabled={sent || !!busy} onClick={doRegen}>
            {I.replay()} Régénérer
          </button>
          <button className="btn btn-danger btn-block" disabled={sent} onClick={reject}>Rejeter le brouillon</button>
        </div>
      )}
    </div>
  );
}

/* --------------------------------------------------------- panneau analyse */
function Panel({ m }: { m: Message }) {
  const wa = m.channel === "whatsapp"
    ? <div className="wa-win">⏱ Fenêtre de service WhatsApp : 14 h restantes</div>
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

  function manualSend() {
    const val = (replyRef.current?.value || "").trim();
    if (!val) { toast("warn", "Écrivez d'abord une réponse"); return; }
    if (m.risk === "Élevé" || m.risk === "Critique") {
      toast("err",
        `Validation requise : ${m.risk === "Critique" ? "manager + 2e approbateur" : "agent expérimenté"}`,
        "Verrou serveur — utilisez le brouillon IA ou demandez une validation.");
      return;
    }
    m.outgoing.push(val); emit();
    toast("ok", `Réponse manuelle envoyée sur ${chLabel(m.channel)}`, `Niveau ${m.risk} — envoi autorisé par la politique.`);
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
          <button className="btn btn-secondary btn-sm" onClick={() => toast("ok", "Message assigné à Amine Khaldi", "Vous recevez les notifications de cette conversation.")}>
            Assigner
          </button>
          <button
            className="btn btn-secondary btn-sm"
            onClick={() => {
              m.status = "Escaladé"; touch(m); setEscalated(true); emit();
              toast("warn", "Message escaladé au manager", "Cible : 15 min — la file reste visible.");
            }}
          >
            Escalader
          </button>
        </div>
      </div>

      <div className="conv-body" ref={bodyRef}>
        {banner}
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
                <div className="att-name">{a.name}</div>
                <div className="att-meta">{a.meta}</div>
                <span className="att-scan">{I.check()}Scan antivirus OK</span>
              </div>
            </div>
          ) : (
            <div className="att" key={a.name}>
              <div className="att-ic" aria-hidden="true">PDF</div>
              <div style={{ minWidth: 0 }}>
                <div className="att-name">{a.name}</div>
                <div className="att-meta">{a.meta}</div>
                <span className="att-scan">{I.check()}Scan antivirus OK</span>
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
          <button className="btn btn-ghost btn-sm" onClick={() => toast("info", "Sélecteur de fichiers (démonstration)", "Les pièces jointes sont scannées avant tout envoi.")}>
            {I.clip()} Joindre
          </button>
          <div className="row-line">
            <span className="reply-hint">
              {needValidation ? "L'envoi respecte la politique de risque." : `Niveau ${m.risk} — envoi libre.`}
            </span>
            <button className="btn btn-primary btn-sm" onClick={manualSend}>{I.send()} Envoyer</button>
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
  const timers = useRef<number[]>([]);

  const list = filteredMessages();
  const sel = findMsg(state.selectedId) || list[0];

  /* ---- démo animée ---- */
  function clearTimers() {
    timers.current.forEach((t) => window.clearTimeout(t));
    timers.current = [];
  }
  function T(fn: () => void, ms: number) {
    timers.current.push(window.setTimeout(fn, ms));
  }
  function runDemo() {
    clearTimers();
    const idx = state.messages.findIndex((m) => m.id === "demo1");
    if (idx !== -1) state.messages.splice(idx, 1);
    const demo: Message = JSON.parse(JSON.stringify(state.demoMessage));
    if (state.selectedId === "demo1") state.selectedId = "m1";
    emit();
    T(() => {
      state.messages.unshift(demo);
      state.selectedId = demo.id;
      state.editingDraft = false;
      demo._phase = "skel";
      emit();
      toast("info", "Nouveau message WhatsApp", "Omar Fassi · analyse en cours (catégorie, risque, brouillon)…");
    }, 1000);
    T(() => { if (demo._phase === "skel") { demo._phase = "score"; emit(); } }, 2400);
    T(() => { if (demo._phase === "score") { demo._phase = "typing"; emit(); } }, 3500);
    T(() => {
      if (demo._phase === "typing") { demo._phase = "ready"; emit(); }
      state.demoPending = false;
    }, 3500 + Math.min(demo.draft.text.length * 24, 5000) + 1300);
  }

  useEffect(() => {
    if (state.demoPending) runDemo();
    return clearTimers;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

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
        m.status = "Rejeté"; touch(m); emit();
        toast("err", "Brouillon rejeté", "Rien n'a été envoyé.");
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
              aria-label="Rejouer la démonstration"
              onClick={() => { toast("info", "Démonstration relancée", "Nouveau message, analyse, brouillon…"); runDemo(); }}
            >
              {I.replay()} Rejouer la démo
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
              onChange={(e) => { state.q = e.target.value; clearTouched(); emit(); }}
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
              className={`mrow rc-${lcls(m.risk)}${m.id === state.selectedId ? " on" : ""}${m.id === "demo1" ? " enter flash" : ""}`}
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
