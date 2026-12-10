"use client";
/* Coque applicative :
   - /login → plein écran sans rail ;
   - ailleurs → rail + vue, avec garde d'authentification (splash pendant la synchro). */
import { useEffect, useState, type ReactNode } from "react";
import { usePathname, useRouter } from "next/navigation";
import { state, emit, syncAuthFromStorage, useTick } from "@/lib/store";
import Rail from "./Rail";

function BootSplash() {
  return (
    <div className="boot" role="status" aria-label="Chargement">
      <span className="brand-mark boot-mark" aria-hidden="true">SI</span>
      <span className="boot-word">Social <em>Inbox</em></span>
      <span className="boot-bar" aria-hidden="true" />
    </div>
  );
}

function LoginShell({ children }: { children: ReactNode }) {
  useTick();
  const router = useRouter();
  useEffect(() => {
    if (state.authed) router.replace("/inbox");
  }, [router]);
  return <div className="login-wrap">{children}</div>;
}

export default function Shell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const [ready, setReady] = useState(false);
  useTick();

  useEffect(() => {
    syncAuthFromStorage();
    setReady(true);
  }, []);

  useEffect(() => {
    if (ready && !state.authed && pathname !== "/login") router.replace("/login");
  }, [ready, pathname, router]);

  if (pathname === "/login") return <LoginShell>{children}</LoginShell>;
  if (!ready || !state.authed) return <BootSplash />;

  return (
    <div className="app">
      <Rail />
      <main className="main" id="view" tabIndex={-1}>{children}</main>
    </div>
  );
}
