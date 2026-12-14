"use client";
/* Rail de navigation — compteurs live, pastille « 4 canaux en ligne », déconnexion. */
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useTick, pendingCount, spam, setAuthed, state, dashboard } from "@/lib/store";
import { api, perform } from "@/lib/api";
import { I } from "@/lib/ui";

function PowerIcon() {
  return (
    <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor"
      strokeWidth="2.2" strokeLinecap="round" aria-hidden="true">
      <path d="M12 3v8" />
      <path d="M6.5 6.8a7.5 7.5 0 1 0 11 0" />
    </svg>
  );
}

async function logout(push: (href: string) => void) {
  await api.logout();
  setAuthed(false);
  push("/login");
}

interface NavDef {
  id: string; label: string; icon: (c?: string) => React.ReactElement;
  cnt?: "inbox" | "spam" | "cand"; hot?: boolean; spamHot?: boolean;
}

const NAV: NavDef[] = [
  { id: "inbox", label: "Boîte de validation", icon: I.inbox, cnt: "inbox", hot: true },
  { id: "risk", label: "Risque et politiques", icon: I.shield },
  { id: "spam", label: "Suspects et spam", icon: I.ban, cnt: "spam", spamHot: true },
  { id: "categories", label: "Catégories", icon: I.tag },
  { id: "reclassify", label: "Reclassement", icon: I.refresh },
  { id: "candidates", label: "Candidats (CV)", icon: I.users, cnt: "cand" },
  { id: "stats", label: "Statistiques", icon: I.chart },
  { id: "channels", label: "Canaux et équipe", icon: I.plug },
];

function Counter({ kind, val, hot, spamHot }: { kind: string; val: number; hot?: boolean; spamHot?: boolean }) {
  return (
    <span
      className={`cnt${hot && val > 0 ? " hot" : ""}${spamHot ? " spam" : ""} pop`}
      id={`cnt-${kind}`}
      data-k={kind}
    >
      {val}
    </span>
  );
}

export default function Rail() {
  useTick();
  const router = useRouter();
  const pathname = usePathname();
  const active = pathname.replace(/^\//, "").split("/")[0] || "inbox";
  const pending = pendingCount();

  return (
    <nav className="rail" aria-label="Navigation principale">
      <div className="brand">
        <span className="brand-mark" aria-hidden="true">SI</span>
        <span className="brand-name">Social<span className="brand-accent">Inbox</span></span>
      </div>
      <div className="live"><span className="live-dot" aria-hidden="true" />{dashboard.channels.filter((c) => c.enabled).length} canaux configurés</div>
      <ul className="nav">
        {NAV.filter((n) => dashboard.user?.role !== "reader" || n.id === "stats").map((n) => (
          <li key={n.id}>
            <Link
              href={`/${n.id}`}
              className="nav-item"
              aria-current={active === n.id ? "page" : undefined}
            >
              {n.icon()}
              <span className="txt">{n.label}</span>
              {n.cnt === "inbox" ? <Counter kind="inbox" val={pending} hot /> : null}
              {n.cnt === "spam" ? <Counter kind="spam" val={spam.counters.rail} spamHot /> : null}
              {n.cnt === "cand" ? <Counter kind="cand" val={state.candidates.length} /> : null}
            </Link>
          </li>
        ))}
      </ul>
      <div className="rail-foot">
        <div className="user">
          <div className="avatar" aria-hidden="true">{dashboard.user?.name.split(" ").map((s) => s[0]).join("").slice(0, 2)}</div>
          <div className="user-meta">
            <div className="user-name">{dashboard.user?.name}</div>
            <div className="user-role">{dashboard.user?.role} · {dashboard.user?.organization}</div>
          </div>
          <button
            id="logoutBtn"
            className="logout"
            aria-label="Se déconnecter"
            title="Se déconnecter"
            onClick={() => { void perform(() => logout((href) => router.replace(href))); }}
          >
            <PowerIcon />
          </button>
        </div>
      </div>
    </nav>
  );
}
