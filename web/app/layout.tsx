import type { Metadata } from "next";
import { Inter, JetBrains_Mono, Noto_Sans_JP } from "next/font/google";
import "./globals.css";

const inter = Inter({ subsets: ["latin"], variable: "--font-inter" });
const noto = Noto_Sans_JP({ subsets: ["latin"], weight: ["400", "500", "700", "900"], variable: "--font-noto" });
const mono = JetBrains_Mono({ subsets: ["latin"], variable: "--font-mono" });

export const metadata: Metadata = {
  title: "IRUMIME — 思考を止めない、大西配列の次世代AI IME",
  description:
    "英数/かな切替ゼロ。368万語MARISA-Trie × Metal GPU zenz 95M × Qwen2.5-1.5B。シンプルで軽やかなmacOSネイティブAI IME。",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="ja" className={`${inter.variable} ${noto.variable} ${mono.variable}`}>
      <body className="min-h-screen bg-white text-slate-900 antialiased selection:bg-sky-100 selection:text-sky-900 font-[family-name:var(--font-noto),var(--font-inter),sans-serif]">
        {children}
      </body>
    </html>
  );
}
