"use client";
/* Écran 8 — Canaux et équipe : connecteurs, test webhook, règles de validation, rôles. */

import { useState } from "react";
import { mockApi } from "@/lib/mockApi";
import { I } from "@/lib/ui";
import { useToast } from "@/components/Toasts";

interface ChDef { id: string; name: string; logo: string; color: string; status: string; tone: string; detail: string; metas: { k: string; v: string }[] }

function ChannelCard({ c, i }: { c: ChDef; i: number }) {
  const toast = useToast();
  const [testing, setTesting] = useState(false);
  const [cfg, setCfg] = useState(false);
  void cfg;

  async function test() {
    if (testing) return;
    setTesting(true);
    const res = await mockApi.testWebhook(c.id);
    setTesting(false);
    if (c.id === "fb") {
      toast("warn", "Webhook vérifié — en attente de la validation Meta", `${res.latencyMs} ms · la signature est valide.`);
    } else {
      toast("ok", "Webhook vérifié — signature valide", `${res.latencyMs} ms · ${c.name}`);
    }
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
        <button className="btn btn-secondary btn-sm" data-test={c.id} onClick={test} disabled={testing}>
          {testing ? "Test…" : "Tester le webhook"}
        </button>
        <button
          className="btn btn-ghost btn-sm"
          onClick={() => { setCfg(true); toast("info", `Configuration de ${c.name}`, "Éditeur de connecteur ouvert (démonstration)."); }}
        >
          Reconfigurer
        </button>
      </div>
    </div>
  );
}

export default function ChannelsPage() {
  const toast = useToast();
  const channels = mockApi.channels as ChDef[];
  const rulesList = mockApi.validationRules as { id: string; label: string; note: string; checked: boolean; forced: boolean }[];
  const team = mockApi.team as { name: string; email: string; role: string; can: string }[];
  const [checks, setChecks] = useState<Record<string, boolean>>(
    Object.fromEntries(rulesList.map((r) => [r.id, r.checked]))
  );

  return (
    <div className="page stagger">
      <div className="page-head">
        <div>
          <h1>Canaux et équipe</h1>
          <div className="sub">4 canaux connectés · les signatures webhook sont vérifiées avant ingestion.</div>
        </div>
        <div className="row-line">
          <span className="risk r-faible"><span className="dot" />3 connectés</span>
          <span className="risk r-moyen"><span className="dot" />1 action requise</span>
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
                  <td><span className="cat">{t.role}</span></td>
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
    </div>
  );
}
