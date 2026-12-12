import type { Metadata } from "next";
import { Inter, JetBrains_Mono } from "next/font/google";
import "./globals.css";

const inter = Inter({
  subsets: ["latin"],
  variable: "--font-inter",
  display: "swap",
});

const jetbrainsMono = JetBrains_Mono({
  subsets: ["latin"],
  variable: "--font-jetbrains-mono",
  display: "swap",
});

export const metadata: Metadata = {
  title: "ReconFlow — 3-Way Invoice Reconciliation Console",
  description:
    "Event-driven 3-way match traceability console for Purchase Orders, Goods Receipts, and Invoices orchestrated via n8n Queue Mode and FastAPI.",
  openGraph: {
    title: "ReconFlow — 3-Way Invoice Reconciliation Console",
    description:
      "Event-driven 3-way match reconciliation engine with n8n Queue Mode, FastAPI Decimal core, signed HITL approvals, and DLQ replay.",
    type: "website",
  },
  icons: {
    icon: "/icon.svg",
  },
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" className={`${inter.variable} ${jetbrainsMono.variable} dark`}>
      <body className="min-h-screen bg-[#090B0F] font-sans text-[#E6EDF3] antialiased selection:bg-[#3B82F6]/30 selection:text-white">
        {children}
      </body>
    </html>
  );
}
