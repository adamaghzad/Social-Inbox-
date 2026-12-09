"use client";
/* Racine : redirection vers la boîte de validation.
   Implémentation client (router.replace) compatible avec l'export statique
   GitHub Pages — un redirect() serveur ne serait pas exécuté à l'export. */

import { useEffect } from "react";
import { useRouter } from "next/navigation";

export default function Home() {
  const router = useRouter();
  useEffect(() => {
    router.replace("/inbox");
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
      Ouverture de la boîte de validation…
    </div>
  );
}
