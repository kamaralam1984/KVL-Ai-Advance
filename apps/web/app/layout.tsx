import type { Metadata, Viewport } from "next";
import { Inter, JetBrains_Mono } from "next/font/google";
import { connection } from "next/server";
import type { ReactNode } from "react";

import "./globals.css";

const inter = Inter({ subsets: ["latin"], variable: "--font-inter", display: "swap" });
const mono = JetBrains_Mono({ subsets: ["latin"], variable: "--font-mono-face", display: "swap" });

export const metadata: Metadata = {
  title: { default: "KVL AI CALL", template: "%s · KVL AI CALL" },
  description: "AI calling, CRM, telephony and automation control center.",
  robots: { index: false, follow: false },
};

export const viewport: Viewport = { themeColor: "#070d18", colorScheme: "dark" };

export default async function RootLayout({ children }: { children: ReactNode }) {
  // Every page renders per request: required for the per-request CSP nonce (proxy.ts)
  // and for session-aware rendering.
  await connection();
  return (
    <html lang="en" className={`${inter.variable} ${mono.variable}`}>
      {/* Browser extensions (e.g. Grammarly) add attributes to <body> before React
          hydrates. This silences only <body>'s own attributes; mismatches anywhere
          inside the app are still reported. */}
      <body className="antialiased" suppressHydrationWarning>
        {children}
      </body>
    </html>
  );
}
