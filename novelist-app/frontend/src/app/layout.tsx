import type { Metadata } from "next";
import { Geist, Geist_Mono } from "next/font/google";
import { TooltipProvider } from "@/components/ui/tooltip";
import "./globals.css";

const geistSans = Geist({
  variable: "--font-geist-sans",
  subsets: ["latin"],
});

const geistMono = Geist_Mono({
  variable: "--font-geist-mono",
  subsets: ["latin"],
});

export const metadata: Metadata = {
  title: "Auto Novelist - AI 自动小说创作平台",
  description: "AI 驱动的中文小说自动创作平台，从灵感到成书一气呵成",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="zh-CN" className={`${geistSans.variable} ${geistMono.variable} h-full antialiased`}>
      <body className="min-h-full flex flex-col bg-background text-foreground">
        <header className="border-b sticky top-0 bg-background/95 backdrop-blur z-50">
          <div className="container mx-auto flex h-14 items-center px-4 max-w-7xl">
            <a href="/" className="font-bold text-lg flex items-center gap-2 no-underline text-foreground">
              🤖 Auto Novelist
            </a>
            <nav className="ml-auto flex items-center gap-6 text-sm text-muted-foreground">
              <a href="/" className="hover:text-foreground transition-colors">
                我的项目
              </a>
              <a href="/settings" className="hover:text-foreground transition-colors">
                设置
              </a>
            </nav>
          </div>
        </header>
        <main className="flex-1"><TooltipProvider>{children}</TooltipProvider></main>
      </body>
    </html>
  );
}
