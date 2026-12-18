import type { Metadata } from "next";
import localFont from "next/font/local";
import "./globals.css";

const inter = localFont({
  src: "./fonts/Inter-latin-variable.woff2",
  weight: "100 900",
  style: "normal",
  variable: "--font-sans",
  display: "swap",
});

const newsreader = localFont({
  src: [
    { path: "./fonts/Newsreader-latin-400.woff2", weight: "400", style: "normal" },
    { path: "./fonts/Newsreader-latin-500.woff2", weight: "500", style: "normal" },
    { path: "./fonts/Newsreader-latin-600.woff2", weight: "600", style: "normal" },
  ],
  variable: "--font-serif",
  display: "swap",
});

export const metadata: Metadata = {
  title: "Rulebook - Legal Contract Review & Playbook",
  description:
    "Privacy-first B2B legal contract redlining workspace, Living Playbook handbook, and counsel feedback review.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" className={`${inter.variable} ${newsreader.variable}`}>
      <body>{children}</body>
    </html>
  );
}
