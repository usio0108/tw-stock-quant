import type { Metadata } from "next"
import { Inter } from "next/font/google"
import { ChatPanel } from "@/components/chat-panel"
import { Sidebar } from "@/components/sidebar"
import { getAiStatus } from "@/lib/ai-config"
import { getSettings } from "@/lib/server-settings"
import "./globals.css"

const inter = Inter({ subsets: ["latin"], variable: "--font-sans" })

export const metadata: Metadata = {
  title: "台股分析",
  description: "台灣股市量化分析系統",
}

export default async function RootLayout({ children }: { children: React.ReactNode }) {
  const { text, ai, provider } = await getSettings()
  return (
    <html lang="zh-TW" className={`dark ${inter.variable} ${text === "large" ? "text-large" : ""}`}>
      <body className="flex h-screen bg-background text-foreground antialiased">
        <Sidebar />
        <main className="flex-1 overflow-auto pb-14 md:pb-0">{children}</main>
        {ai !== "off" && <ChatPanel via={ai} ready={ai === "cli" || (await getAiStatus(provider)).ready} />}
      </body>
    </html>
  )
}
