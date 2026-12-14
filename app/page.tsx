"use client";
/* Racine : redirige selon l'état d'authentification — connecté → /inbox, sinon → /login. */

import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { state, syncAuthFromStorage } from "@/lib/store";

export default function Home() {
  const router = useRouter();
  useEffect(() => {
    void syncAuthFromStorage().then(() => router.replace(state.authed ? "/inbox" : "/login"));
  }, [router]);

  return (
    <div
      style={{
        minHeight: "60vh",
        display: "grid",
        placeItems: "center",
        fontFamily: "var(--head)",
        fontWeight: 600,
        color: "var(--muted)",
      }}
    >
      Ouverture de Social Inbox…
    </div>
  );
}
