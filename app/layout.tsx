import type { Metadata, Viewport } from "next";
import "./globals.css";
import Shell from "@/components/Shell";
import RouteFx from "@/components/RouteFx";
import MotionFX from "@/components/MotionFX";
import { ToastProvider } from "@/components/Toasts";

export const metadata: Metadata = {
  title: "Social Inbox — Boîte de validation unifiée",
  description:
    "Unifiez Email, WhatsApp, Telegram et Facebook. Classification IA, niveau de risque, filtre anti-spam et brouillons — rien n'est envoyé sans validation humaine.",
  applicationName: "Social Inbox",
};

export const viewport: Viewport = {
  themeColor: "#0B1020",
  width: "device-width",
  initialScale: 1,
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="fr">
      <body>
        <ToastProvider>
          <Shell>{children}</Shell>
          <RouteFx />
          <MotionFX />
        </ToastProvider>
      </body>
    </html>
  );
}
