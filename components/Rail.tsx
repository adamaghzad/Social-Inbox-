"use client";
/* Rail de navigation — compteurs live, pastille « 4 canaux en ligne ». */
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useTick, pendingCount, spam } from "@/lib/store";
import { I } from "@/lib/ui";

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
  const pathname = usePathname();
  const active = pathname.replace(/^\//, "").split("/")[0] || "inbox";
  const pending = pendingCount();

  return (
    <nav className="rail" aria-label="Navigation principale">
      <div className="brand">
        <span className="brand-mark" aria-hidden="true">SI</span>
        <span className="brand-name">Social<span className="brand-accent">Inbox</span></span>
      </div>
      <div className="live"><span className="live-dot" aria-hidden="true" />4 canaux en ligne</div>
      <ul className="nav">
        {NAV.map((n) => (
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
              {n.cnt === "cand" ? <Counter kind="cand" val={63} /> : null}
            </Link>
          </li>
        ))}
      </ul>
      <div className="rail-foot">
        <div className="user">
          <div className="avatar" aria-hidden="true">AK</div>
          <div>
            <div className="user-name">Amine Khaldi</div>
            <div className="user-role">Admin · Atlas Maroc</div>
          </div>
        </div>
      </div>
    </nav>
  );
}
