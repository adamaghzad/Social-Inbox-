"use client";
/* Écran 8 — Canaux et équipe : connecteurs, test webhook, règles de validation, rôles. */

import { useState } from "react";
import { api, post, put, patch, perform, type ChannelAccount } from "@/lib/api";
import { dashboard, refresh, useTick } from "@/lib/store";
import { I } from "@/lib/ui";
import { useToast } from "@/components/Toasts";

type ChDef = ChannelAccount;

function ChannelCard({ c, i }: { c: ChDef; i: number }) {
  const toast = useToast();
  const [testing, setTesting] = useState(false);
  const [cfg, setCfg] = useState(false);
  const [identity, setIdentity] = useState(c.external_id);
  const [credentials, setCredentials] = useState("");
  const [config, setConfig] = useState("{}");

  async function test() {
    if (testing) return;
    setTesting(true);
    await perform(async () => { const res = await post<{ ok: boolean; latencyMs: number }>(`/accounts/${c.id}/test`); await refresh(); toast(res.ok ? "ok" : "warn", res.ok ? "Connexion vérifiée" : "Webhook à configurer", `${res.latencyMs} ms · ${c.name}`); });
    setTesting(false);
  }

  return (
    <div className="card hoverable ch-card" style={{ animationDelay: `${i * 60}ms` }}>
      <div className="ch-top">
        <div className="ch-logo" style={{ background: c.color }} aria-hidden="true">{c.logo}</div>
        <div style={{ minWidth: 0 }}>
          <h3>{c.name}</h3>
          <span className={`ch-status ${c.tone === "ok" ? "pill-ok" : "pill-warn"}`} style={{ marginTop: 5 }}>
            {c.tone === "ok" ? I.check() : "⚠"} {c.status}
          </span>
        </div>
      </div>
      <div className="ch-detail">{c.detail}</div>
      <div className="ch-metas">
        {c.metas.map((m) => (
          <div key={m.k}><div className="m-k">{m.k}</div><div className="m-v">{m.v}</div></div>
        ))}
      </div>
      <div className="row-line" style={{ marginTop: 2 }}>
        <button className="btn btn-secondary btn-sm" data-test={c.id} onClick={test} disabled={testing || c.id.startsWith("new-")}>
          {testing ? "Test…" : "Tester le webhook"}
        </button>
        <button
          className="btn btn-ghost btn-sm"
          onClick={() => setCfg(true)}
        >
          Reconfigurer
        </button>
      </div>
      {!c.id.startsWith("new-") ? <div className="row-line">
        <button className="btn btn-ghost btn-sm" onClick={() => { void perform(async () => { await patch(`/accounts/${c.id}`, { enabled: !c.enabled }); await refresh(); }); }}>{c.enabled ? "Désactiver" : "Activer"}</button>
        <button className="btn btn-ghost btn-sm" onClick={() => { void perform(async () => { const result = await post<{ dashboardSetupRequired?: boolean }>(`/accounts/${c.id}/connect`); await refresh(); toast("ok", "Abonnement configuré", result.dashboardSetupRequired ? "Vérifiez également le callback de l’application dans le tableau de bord Meta." : undefined); }); }}>Connecter</button>
        {c.channel === "email" ? <button className="btn btn-ghost btn-sm" onClick={() => { void perform(async () => { await post(`/accounts/${c.id}/sync`); toast("ok", "Synchronisation Gmail en file"); }); }}>Synchroniser</button> : null}
        {c.channel === "whatsapp" ? <button className="btn btn-ghost btn-sm" onClick={() => { void perform(async () => { await post(`/accounts/${c.id}/templates/sync`); await refresh(); toast("ok", "Modèles approuvés synchronisés"); }); }}>Modèles approuvés</button> : null}
      </div> : null}
      {cfg ? <div className="overlay"><form className="dialog" role="dialog" aria-modal="true" aria-label={`Configuration ${c.name}`} onSubmit={(e) => { e.preventDefault(); void perform(async () => {
        const body = { channel: c.channel, external_id: identity, name: c.name, credentials: JSON.parse(credentials), config: JSON.parse(config), enabled: true };
        if (c.id.startsWith("new-")) await post("/accounts", body); else await put(`/accounts/${c.id}`, body);
        setCfg(false); setCredentials(""); await refresh(); toast("ok", "Canal enregistré", "Les identifiants sont chiffrés côté serveur.");
      }); }}>
        <h2>{c.name}</h2>
        <label className="label">Identifiant du compte<input className="input" required value={identity} disabled={!c.id.startsWith("new-")} onChange={(e) => setIdentity(e.target.value)} /></label>
        <label className="label">Identifiants (JSON)<textarea className="textarea" required value={credentials} autoComplete="off" onChange={(e) => setCredentials(e.target.value)} placeholder={c.channel === "telegram" ? '{"bot_token":"…","webhook_secret":"…"}' : c.channel === "email" ? '{"refresh_token":"…"}' : '{"access_token":"…","app_secret":"…","verify_token":"…"}'} /></label>
        <label className="label">Configuration (JSON)<textarea className="textarea" value={config} onChange={(e) => setConfig(e.target.value)} placeholder='{"waba_id":"…"} ou {"pubsub_topic":"…"}' /></label>
        <div className="dialog-foot"><button className="btn btn-secondary" type="button" onClick={() => { setCfg(false); setCredentials(""); }}>Annuler</button><button className="btn btn-primary" type="submit">Enregistrer</button></div>
      </form></div> : null}
    </div>
  );
}

export default function ChannelsPage() {
  useTick();
  const toast = useToast();
  const channels: ChDef[] = [["email", "Email", "E", "#334155"], ["whatsapp", "WhatsApp", "W", "#15803D"], ["telegram", "Telegram", "T", "#0369A1"], ["facebook", "Facebook", "f", "#1D4ED8"]].map(([channel, name, logo, color]) => dashboard.channels.find((c) => c.channel === channel) || { id: `new-${channel}`, channel, name, logo, color, status: "Non configuré", tone: "warn", detail: "Connectez un compte pour recevoir les messages.", metas: [], external_id: "", enabled: false });
  const rulesList = dashboard.riskPolicies.map((policy, i) => ({ id: `v${i+1}`, label: `${policy.level} — ${policy.validation}`, note: "Validation obligatoire côté serveur ; auto-envoi interdit.", checked: true, forced: true }));
  const team = dashboard.team;
  const [newMember, setNewMember] = useState(false);
  const [memberName, setMemberName] = useState(""); const [memberEmail, setMemberEmail] = useState("");
  const [memberPassword, setMemberPassword] = useState(""); const [memberRole, setMemberRole] = useState("agent");
  const [memberPhone, setMemberPhone] = useState("");
  const [checks, setChecks] = useState<Record<string, boolean>>(
    Object.fromEntries(rulesList.map((r) => [r.id, r.checked]))
  );

  return (
    <div className="page stagger">
      <div className="page-head">
        <div>
          <h1>Canaux et équipe</h1>
          <div className="sub">{dashboard.channels.filter((c) => c.enabled).length} canaux configurés · signatures vérifiées avant ingestion.</div>
        </div>
        <div className="row-line">
          <span className="risk r-faible"><span className="dot" />{dashboard.channels.filter((c) => c.enabled).length} configurés</span>
          <button className="btn btn-secondary" onClick={() => setNewMember(true)}>Ajouter un membre</button>
        </div>
      </div>

      <div className="ch-grid" style={{ marginBottom: 20 }}>
        {channels.map((c, i) => <ChannelCard key={c.id} c={c} i={i} />)}
      </div>

      <div className="grid two-col" style={{ gridTemplateColumns: "1fr 1fr", alignItems: "start" }}>
        <div className="card" style={{ padding: 20, animationDelay: "300ms" }}>
          <div className="sec-title">Règles de validation par risque</div>
          {rulesList.map((r) => (
            <label className="rule-line" key={r.id} data-vr={r.id}>
              <input
                type="checkbox"
                checked={checks[r.id]}
                disabled={r.forced}
                onChange={(e) => {
                  if (r.forced) return;
                  setChecks((m) => ({ ...m, [r.id]: e.target.checked }));
                  toast(e.target.checked ? "ok" : "warn", "Règle de validation mise à jour", r.label);
                }}
              />
              <span>{r.label}<span className="rl-note">{r.note}</span></span>
            </label>
          ))}
          <div className="callout" style={{ marginTop: 12 }}>
            {I.shield()}
            <span>Ces règles sont appliquées <strong>côté serveur</strong> — l&apos;interface ne fait que les refléter.</span>
          </div>
        </div>

        <div className="tbl-wrap" style={{ animationDelay: "360ms" }}>
          <table className="tbl">
            <thead><tr><th>Membre</th><th>Rôle</th><th>Peut valider</th></tr></thead>
            <tbody>
              {team.map((t) => (
                <tr key={t.email}>
                  <td>
                    <div className="cell-main">{t.name}</div>
                    <div className="cell-sub">{t.email}</div>
                  </td>
                  <td><select className="select" aria-label={`Rôle de ${t.name}`} value={t.role} onChange={(e) => { const role = e.target.value; void perform(async () => { await patch(`/team/${t.id}`, { role, active: t.active }); await refresh(); }); }}>{["reader", "agent", "senior", "admin"].map((r) => <option key={r}>{r}</option>)}</select><button className="btn btn-ghost btn-sm" onClick={() => { void perform(async () => { await patch(`/team/${t.id}`, { role: t.role, active: !t.active }); await refresh(); }); }}>{t.active ? "Désactiver" : "Activer"}</button></td>
                  <td>{t.can}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <div className="callout" style={{ marginTop: 16, gridColumn: "1 / -1", animationDelay: "420ms" }}>
          {I.info()}
          <span>Un même membre ne peut jamais donner les deux validations d&apos;un message Critique (verrou serveur + audit).</span>
        </div>
      </div>
      {newMember ? <div className="overlay"><form className="dialog" role="dialog" aria-modal="true" aria-label="Ajouter un membre" onSubmit={(e) => { e.preventDefault(); void perform(async () => { await post("/team", { name: memberName, email: memberEmail, password: memberPassword, role: memberRole, phone: memberPhone || null }); setMemberPassword(""); setMemberPhone(""); setNewMember(false); await refresh(); toast("ok", "Membre créé"); }); }}>
        <h2>Ajouter un membre</h2><label className="label">Nom<input className="input" required value={memberName} onChange={(e) => setMemberName(e.target.value)} /></label>
        <label className="label">E-mail<input type="email" className="input" required value={memberEmail} onChange={(e) => setMemberEmail(e.target.value)} /></label>
        <label className="label">Téléphone pour les alertes SMS (facultatif)<input type="tel" className="input" value={memberPhone} placeholder="+212…" onChange={(e) => setMemberPhone(e.target.value)} /></label>
        <label className="label">Mot de passe initial<input type="password" className="input" required minLength={12} value={memberPassword} onChange={(e) => setMemberPassword(e.target.value)} /></label>
        <label className="label">Rôle<select className="select" value={memberRole} onChange={(e) => setMemberRole(e.target.value)}>{["reader", "agent", "senior", "admin"].map((r) => <option key={r}>{r}</option>)}</select></label>
        <div className="dialog-foot"><button type="button" className="btn btn-secondary" onClick={() => { setNewMember(false); setMemberPassword(""); }}>Annuler</button><button type="submit" className="btn btn-primary">Créer</button></div>
      </form></div> : null}
    </div>
  );
}
