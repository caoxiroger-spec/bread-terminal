import type { Metadata, Viewport } from "next";
import { Suspense } from "react";
import "./globals.css";
import Sidebar from "@/components/layout/Sidebar";
import TopBar from "@/components/layout/TopBar";
import PreferencesBoot from "@/components/layout/PreferencesBoot";

export const viewport: Viewport = { width: "device-width", initialScale: 1, viewportFit: "cover" };

export const metadata: Metadata = {
  title: "Bread-terminal",
  icons: { icon: "/bread-icon.png", apple: "/bread-icon.png" },
  description: "专业投研估值工作台 - DCF 估值 · 市场数据 · 股票新闻 · Excel 模型",
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="zh-CN">
      <body className="min-h-screen bg-terminal-bg text-terminal-text">
        <PreferencesBoot />
        <Suspense><Sidebar /></Suspense>
        <TopBar />
        <main className="terminal-main">{children}</main>
      </body>
    </html>
  );
}
