/* Icônes + pastilles de risque/canal/statut (mêmes classes CSS que le prototype). */
import type { ReactNode } from "react";
import type { Message, Risk, Channel } from "./types";

const S = (d: ReactNode, w = 18, sw = 1.8, cls?: string) => (
  <svg className={cls} width={w} height={w} viewBox="0 0 24 24" fill="none"
    stroke="currentColor" strokeWidth={sw} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    {d}
  </svg>
);

export const I = {
  search: (c?: string) => S(<><circle cx="11" cy="11" r="7" /><path d="M20 20l-3.5-3.5" /></>, 16, 2, c),
  replay: () => S(<><path d="M20 12a8 8 0 1 1-2.3-5.6" /><path d="M20 4v5h-5" /></>, 14, 2.2),
  inbox: (c?: string) => S(<><path d="M3 13h5l1.5 2.5h5L16 13h5" /><path d="M4.5 5.5h15L21 13v6H3v-6z" /></>, 18, 1.8, c),
  shield: (c?: string) => S(<><path d="M12 3l7.5 2.8V12c0 4.6-3.2 7.4-7.5 8.5C7.7 19.4 4.5 16.6 4.5 12V5.8z" /><path d="M12 8.5v4" /><path d="M12 15.5h.01" /></>, 18, 1.8, c),
  ban: (c?: string) => S(<><circle cx="12" cy="12" r="8.5" /><path d="M6 6l12 12" /></>, 18, 1.8, c),
  tag: (c?: string) => S(<><path d="M3 12.5V4.5h8l9.5 9.5-8 8z" /><circle cx="7.8" cy="8.2" r="1.4" /></>, 18, 1.8, c),
  refresh: (c?: string) => S(<><path d="M20.5 12a8.5 8.5 0 1 1-2.5-6" /><path d="M20.5 3.5V9H15" /></>, 18, 1.8, c),
  users: (c?: string) => S(<><circle cx="9" cy="8" r="3.5" /><path d="M2.8 20c.4-3.4 3-5.2 6.2-5.2s5.8 1.8 6.2 5.2" /><path d="M16 5.2a3.5 3.5 0 0 1 0 6.6" /><path d="M17.6 15.2c2.2.7 3.3 2.3 3.6 4.8" /></>, 18, 1.8, c),
  chart: (c?: string) => S(<><path d="M4 20V11" /><path d="M10 20V4.5" /><path d="M16 20v-6.5" /><path d="M21 20H3" /></>, 18, 1.8, c),
  plug: (c?: string) => S(<><path d="M9 3v5" /><path d="M15 3v5" /><path d="M6.5 8h11v3.5a5.5 5.5 0 0 1-11 0z" /><path d="M12 17v4" /></>, 18, 1.8, c),
  ok: () => S(<><circle cx="12" cy="12" r="9" /><path d="M8 12.5l2.7 2.7L16.5 9.5" /></>, 18, 2.4),
  err: () => S(<><circle cx="12" cy="12" r="9" /><path d="M12 7.5v5.5" /><path d="M12 16.5h.01" /></>, 18, 2.4),
  warn: () => S(<><path d="M12 4l9 16H3z" /><path d="M12 10v4" /><path d="M12 17.5h.01" /></>, 18, 2.4),
  info: () => S(<><circle cx="12" cy="12" r="9" /><path d="M12 11v5.5" /><path d="M12 7.5h.01" /></>, 18, 2.4),
  clip: () => S(<path d="M21 11.5l-8.8 8.8a5 5 0 0 1-7.1-7.1l9-9a3.4 3.4 0 0 1 4.8 4.8l-9 9a1.8 1.8 0 0 1-2.5-2.5l8.3-8.3" />, 14, 2),
  plus: () => S(<path d="M12 5v14M5 12h14" />, 14, 2.4),
  down: () => S(<><path d="M12 4v11" /><path d="M7 11l5 5 5-5" /><path d="M4 20h16" /></>, 14, 2.2),
  edit: () => S(<path d="M4 20h4L19 9a2.8 2.8 0 0 0-4-4L4 16z" />, 14, 2),
  send: () => S(<path d="M4 12l16-7-7 16-2.2-6.8z" />, 15, 2),
  help: () => S(<><path d="M9.2 9a3 3 0 1 1 4.4 2.7c-.9.5-1.6 1.1-1.6 2.3" /><path d="M12 17.5h.01" /><circle cx="12" cy="12" r="9" /></>, 15, 2.2),
  okbtn: () => S(<path d="M5 13l4 4L19 7" />, 15, 2.6),
  check: (cls?: string) => S(<path d="M5 13l4 4L19 7" />, 12, 3, cls),
  x: (cls?: string) => S(<path d="M6 6l12 12M18 6L6 18" />, 12, 3, cls),
  up: (cls?: string) => S(<path d="M12 19V5M5 12l7-7 7 7" />, 12, 3, cls),
  bigCheck: () => (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor"
      strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path className="check-draw" d="M5 13l4 4L19 7" />
    </svg>
  ),
};

export function lcls(level: string): string {
  return ({ "Faible": "faible", "Moyen": "moyen", "Élevé": "eleve", "Critique": "critique" } as Record<string, string>)[level] || "moyen";
}
export function riskPill(risk: Risk | string) {
  return <span className={`risk r-${lcls(risk)}`}><span className="dot" aria-hidden="true" />{risk}</span>;
}
export function Meter({ risk }: { risk: Risk | string }) {
  const n = ({ "Faible": 1, "Moyen": 2, "Élevé": 3, "Critique": 4 } as Record<string, number>)[risk] || 1;
  return (
    <span className={`meter m-${lcls(risk)}`} role="img" aria-label={`Niveau ${risk} : ${n} sur 4`}>
      {[0, 1, 2, 3].map((i) => <i key={i} className={i < n ? "on" : ""} />)}
    </span>
  );
}
const CH_LABEL: Record<Channel, string> = { email: "Email", whatsapp: "WhatsApp", telegram: "Telegram", facebook: "Facebook" };
export function chLabel(ch: Channel) { return CH_LABEL[ch]; }
export function ChTag({ ch }: { ch: Channel }) { return <span className={`tag t-${ch}`}>{CH_LABEL[ch]}</span>; }

function stCls(s: string): string {
  if (s.indexOf("Envoyé") === 0) return "st-sent";
  if (s === "Rejeté") return "st-rejected";
  if (s === "Escaladé" || s.indexOf("2e") === 0) return "st-escalated";
  if (s === "À valider") return "st-pending";
  return "st-neutral";
}
function stIco(s: string): ReactNode {
  if (s.indexOf("Envoyé") === 0) return I.check();
  if (s === "Rejeté") return I.x();
  if (s === "Escaladé" || s.indexOf("2e") === 0) return I.up();
  return null;
}
export function StChip({ m }: { m: { status: string } }) {
  return <span className={`st ${stCls(m.status)}`}>{stIco(m.status)}{m.status}</span>;
}
export function scoreCls(v: number) { return v >= 85 ? "sc-hi" : v >= 50 ? "sc-md" : "sc-lo"; }
export function spinner(dark = false) { return <span className={`spinner${dark ? " dark" : ""}`} />; }
