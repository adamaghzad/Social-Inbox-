"use client";
/* Effets de navigation : balise de progression en haut + fondu d'entrée de page. */
import { usePathname } from "next/navigation";
import { useEffect } from "react";

export default function RouteFx() {
  const pathname = usePathname();

  useEffect(() => {
    const view = document.getElementById("view");
    if (view) {
      view.classList.remove("view-enter");
      void view.offsetWidth;
      view.classList.add("view-enter");
    }
    const bar = document.getElementById("routeBar");
    if (!bar) return;
    bar.innerHTML = "<i></i>";
    bar.classList.add("run");
    const t = setTimeout(() => {
      bar.classList.remove("run");
      bar.innerHTML = "";
    }, 780);
    return () => clearTimeout(t);
  }, [pathname]);

  return <div className="route-bar" id="routeBar" aria-hidden="true" />;
}
