"use client";
/* Connexion par session serveur, avec TOTP optionnel. */

import { useState } from "react";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";
import { refresh, connectEvents, REDUCE, dashboard } from "@/lib/store";
import { useToast } from "@/components/Toasts";
import { I } from "@/lib/ui";

function EyeIcon({ open }: { open: boolean }) {
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor"
      strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      {open ? (
        <>
          <path d="M2 12s3.5-6.5 10-6.5S22 12 22 12s-3.5 6.5-10 6.5S2 12 2 12z" />
          <circle cx="12" cy="12" r="2.8" />
        </>
      ) : (
        <>
          <path d="M3 3l18 18" />
          <path d="M10.6 6.2A9.9 9.9 0 0 1 12 6c6.5 0 10 6 10 6a17.4 17.4 0 0 1-3.4 4.1" />
          <path d="M6.4 7.7A16.6 16.6 0 0 0 2 12s3.5 6.5 10 6.5c1.5 0 2.9-.3 4.1-.8" />
          <path d="M9.9 9.9a2.8 2.8 0 0 0 4 4" />
        </>
      )}
    </svg>
  );
}

function GoogleG() {
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" aria-hidden="true">
      <path fill="#4285F4" d="M21.6 12.2c0-.7-.1-1.4-.2-2H12v3.9h5.4a4.6 4.6 0 0 1-2 3v2.6h3.2c1.9-1.8 3-4.4 3-7.5z" />
      <path fill="#34A853" d="M12 22c2.7 0 5-.9 6.6-2.4l-3.2-2.6c-.9.6-2 1-3.4 1-2.6 0-4.8-1.8-5.6-4.2H3.1v2.6A10 10 0 0 0 12 22z" />
      <path fill="#FBBC05" d="M6.4 13.8a6 6 0 0 1 0-3.6V7.6H3.1a10 10 0 0 0 0 8.8l3.3-2.6z" />
      <path fill="#EA4335" d="M12 6c1.5 0 2.8.5 3.8 1.5l2.9-2.9A10 10 0 0 0 3.1 7.6l3.3 2.6C7.2 7.8 9.4 6 12 6z" />
    </svg>
  );
}

function MsLogo() {
  return (
    <svg width="15" height="15" viewBox="0 0 24 24" aria-hidden="true">
      <rect x="3" y="3" width="8.4" height="8.4" fill="#F25022" />
      <rect x="12.6" y="3" width="8.4" height="8.4" fill="#7FBA00" />
      <rect x="3" y="12.6" width="8.4" height="8.4" fill="#00A4EF" />
      <rect x="12.6" y="12.6" width="8.4" height="8.4" fill="#FFB900" />
    </svg>
  );
}

export default function LoginPage() {
  const router = useRouter();
  const toast = useToast();
  const [email, setEmail] = useState("");
  const [pwd, setPwd] = useState("");
  const [totp, setTotp] = useState("");
  const [remember, setRemember] = useState(true);
  const [show, setShow] = useState(false);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);
  const [err, setErr] = useState("");
  const [shake, setShake] = useState(false);

  function fail(msg: string) {
    setErr(msg);
    setShake(true);
    window.setTimeout(() => setShake(false), 480);
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (busy || done) return;
    setErr("");
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) { fail("Adresse e-mail invalide."); return; }
    if (pwd.length < 6) { fail("Le mot de passe doit contenir au moins 6 caractères."); return; }
    setBusy(true);
    try {
      await api.login(email, pwd, totp, remember);
      await refresh(); connectEvents();
    } catch (error) {
      fail(error instanceof Error ? error.message : "Service indisponible."); setBusy(false); return;
    }
    setBusy(false);
    setDone(true);
    window.setTimeout(() => {
      router.replace(dashboard.user?.role === "reader" ? "/stats" : "/inbox");
    }, REDUCE ? 0 : 700);
  }

  const feats = [
    { icon: I.shield(), t: "Validation humaine obligatoire", d: "Rien ne part sans votre feu vert — double validation sur les messages critiques." },
    { icon: I.chart(), t: "Risque & brouillons IA", d: "Analyse de niveau et proposition de réponse sur chaque conversation." },
    { icon: I.plug(), t: "Quatre canaux, une boîte", d: "Email, WhatsApp, Telegram et Facebook réunis dans une seule file." },
  ];

  const stats = [
    { v: "4", l: "canaux pris en charge" },
    { v: "100 %", l: "validation humaine" },
    { v: "24 h", l: "suivi des conversations" },
  ];

  return (
    <div className="login">
      {/* ---------- panneau marque ---------- */}
      <aside className="login-left" aria-hidden="false">
        <div className="lp-blobs" aria-hidden="true">
          <span className="blob b1" />
          <span className="blob b2" />
          <span className="blob b3" />
        </div>

        <div className="lp-top" style={{ animationDelay: "60ms" }}>
          <span className="brand-mark lp-mark">SI</span>
          <span className="lp-word">Social <em>Inbox</em></span>
        </div>

        <div className="lp-mid">
          <h2 className="lp-tag" style={{ animationDelay: "160ms" }}>
            La boîte de contrôle de vos <span className="lp-hl">conversations clients</span>.
          </h2>
          <ul className="lp-feats">
            {feats.map((f, i) => (
              <li key={f.t} style={{ animationDelay: `${300 + i * 110}ms` }}>
                <span className="lp-feat-ic" aria-hidden="true">{f.icon}</span>
                <span>
                  <strong>{f.t}</strong>
                  <span className="lp-feat-d">{f.d}</span>
                </span>
              </li>
            ))}
          </ul>
        </div>

        <div className="lp-bottom">
          <div className="lp-stats">
            {stats.map((s, i) => (
              <div className="lp-stat" key={s.l} style={{ animationDelay: `${700 + i * 90}ms` }}>
                <span className="lp-stat-v">{s.v}</span>
                <span className="lp-stat-l">{s.l}</span>
              </div>
            ))}
          </div>
          <div className="lp-legal">© 2026 Social Inbox · Espace de travail sécurisé</div>
        </div>
      </aside>

      {/* ---------- carte de connexion ---------- */}
      <main className={`login-right${shake ? " shake" : ""}`}>
        <form className="lp-card" onSubmit={submit} noValidate>
          <div className="lp-mobile-brand" style={{ animationDelay: "40ms" }}>
            <span className="brand-mark lp-mark sm">SI</span>
            <span className="lp-word dark">Social <em>Inbox</em></span>
          </div>

          <span className="lp-eyebrow" style={{ animationDelay: "90ms" }}>Accès équipe</span>
          <h1 style={{ animationDelay: "140ms" }}>Bon retour parmi nous</h1>
          <p className="lp-sub" style={{ animationDelay: "190ms" }}>
            Connectez-vous pour valider les messages de vos canaux.
          </p>

          <div className="lp-demo" style={{ animationDelay: "240ms" }}>
            <span className="live-dot" aria-hidden="true" />
            Utilisez le compte créé par votre administrateur.
          </div>

          <label className="label lp-lbl" htmlFor="loginEmail" style={{ animationDelay: "300ms" }}>
            Adresse e-mail
          </label>
          <div className="lp-field" style={{ animationDelay: "340ms" }}>
            <span className="lp-fic" aria-hidden="true">
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
                <rect x="3" y="5" width="18" height="14" rx="2.5" />
                <path d="M3.5 7l8.5 6 8.5-6" />
              </svg>
            </span>
            <input
              id="loginEmail"
              className="input lp-input"
              type="email"
              autoComplete="email"
              placeholder="vous@entreprise.ma"
              aria-label="Adresse e-mail"
              value={email}
              onChange={(e) => { setEmail(e.target.value); setErr(""); }}
            />
          </div>

          <label className="label lp-lbl" htmlFor="loginPwd" style={{ animationDelay: "390ms" }}>
            Mot de passe
          </label>
          <div className="lp-field" style={{ animationDelay: "430ms" }}>
            <span className="lp-fic" aria-hidden="true">
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
                <rect x="4.5" y="10" width="15" height="10" rx="2.5" />
                <path d="M8 10V7.5a4 4 0 0 1 8 0V10" />
              </svg>
            </span>
            <input
              id="loginPwd"
              className="input lp-input"
              type={show ? "text" : "password"}
              autoComplete="current-password"
              placeholder="••••••••"
              aria-label="Mot de passe"
              value={pwd}
              onChange={(e) => { setPwd(e.target.value); setErr(""); }}
            />
            <button
              type="button"
              id="togglePwd"
              className="lp-eye"
              aria-label={show ? "Masquer le mot de passe" : "Afficher le mot de passe"}
              onClick={() => setShow((v) => !v)}
            >
              <EyeIcon open={show} />
            </button>
          </div>

          <div className="lp-row" style={{ animationDelay: "480ms" }}>
            <label className="check-line">
              <input type="checkbox" checked={remember} onChange={(e) => setRemember(e.target.checked)} aria-label="Rester connecté" />
              <span>Rester connecté</span>
            </label>
            <button
              type="button"
              className="lp-link"
              onClick={() => toast("info", "Mot de passe oublié", "Contactez l'administrateur de votre organisation.")}
            >
              Mot de passe oublié ?
            </button>
          </div>

          <label className="label lp-lbl" htmlFor="loginTotp">Code de double authentification (si activé)</label>
          <input id="loginTotp" className="input" inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={totp} onChange={(e) => setTotp(e.target.value)} />

          <div className={`lp-err${err ? " show" : ""}`} role="alert" aria-live="polite">
            {I.err()}
            <span>{err || "…"}</span>
          </div>

          <button
            type="submit"
            id="loginSubmit"
            className={`btn lp-submit${done ? " done" : ""}`}
            disabled={busy || done}
            style={{ animationDelay: "540ms" }}
          >
            {done ? (
              <><span className="lp-check" aria-hidden="true">{I.okbtn()}</span> Bienvenue — redirection…</>
            ) : busy ? (
              <><span className="spin" aria-hidden="true" /> Connexion en cours…</>
            ) : (
              "Se connecter"
            )}
          </button>

          <div className="lp-or" style={{ animationDelay: "590ms" }}><span>ou</span></div>

          <div className="lp-sso" style={{ animationDelay: "630ms" }}>
            <button
              type="button"
              className="btn btn-secondary lp-sso-btn"
              disabled title="SSO non configuré"
            >
              <GoogleG /> Continuer avec Google
            </button>
            <button
              type="button"
              className="btn btn-secondary lp-sso-btn"
              disabled title="SSO non configuré"
            >
              <MsLogo /> Continuer avec Microsoft
            </button>
          </div>

          <p className="lp-foot" style={{ animationDelay: "680ms" }}>
            Session sécurisée par cookie · droits vérifiés côté serveur.
          </p>
        </form>
      </main>
    </div>
  );
}
