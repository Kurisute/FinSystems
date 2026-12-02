import type { Metadata } from "next";
import "./globals.css";
import { SettingsProvider } from "@/lib/settings-context";

export const metadata: Metadata = {
  title: "FinSystems · 个人金融分析与量化估值工作台",
  description: "A/H股实时量价、全球与国内宏观利率决策、DCF价值投资估算、自定义量化回测一体工作台",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="zh-CN" suppressHydrationWarning>
      <body className="min-h-screen bg-slate-950 text-slate-100">
        <SettingsProvider>{children}</SettingsProvider>
      </body>
    </html>
  );
}
