"use client";
/* Coque applicative :
   - /login → plein écran sans rail ;
   - ailleurs → rail + vue, avec garde d'authentification (splash pendant la synchro). */
import { useEffect, useState, type ReactNode } from "react";
import { usePathname, useRouter } from "next/navigation";
import { state, setAuthed, syncAuthFromStorage, useTick, dashboard } from "@/lib/store";
import { useToast } from "./Toasts";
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
  const toast = useToast();
  useTick();

  useEffect(() => {
    void syncAuthFromStorage().finally(() => setReady(true));
  }, []);

  useEffect(() => {
    if (ready && !state.authed && pathname !== "/login") router.replace("/login");
  }, [ready, pathname, router, state.authed]);

  useEffect(() => {
    const expired = () => { setAuthed(false); router.replace("/login"); };
    const failed = (event: Event) => toast("err", "Action impossible", (event as CustomEvent<string>).detail);
    const notify = (event: Event) => toast("info", (event as CustomEvent<string>).detail === "message.received" ? "Nouveau message reçu" : "Alerte de risque ou de délai", "La boîte est actualisée en temps réel.");
    window.addEventListener("session-expired", expired);
    window.addEventListener("api-error", failed);
    window.addEventListener("inbox-notification", notify);
    return () => { window.removeEventListener("session-expired", expired); window.removeEventListener("api-error", failed); window.removeEventListener("inbox-notification", notify); };
  }, [router, toast]);

  useEffect(() => {
    if (ready && state.authed && dashboard.user?.role === "reader" && pathname !== "/stats") router.replace("/stats");
  }, [ready, pathname, router, state.authed]);

  if (pathname === "/login") return <LoginShell>{children}</LoginShell>;
  if (!ready || !state.authed) return <BootSplash />;

  return (
    <div className="app">
      <Rail />
      <main className="main" id="view" tabIndex={0}>{children}</main>
    </div>
  );
}
