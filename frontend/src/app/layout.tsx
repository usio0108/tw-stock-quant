import type { Metadata } from "next"
import { Inter } from "next/font/google"
import { ChatPanel } from "@/components/chat-panel"
import { SettingsDialog } from "@/components/settings-dialog"
import { Sidebar } from "@/components/sidebar"
import { UpdateNotice } from "@/components/update-notice"
import { getAiStatuses } from "@/lib/ai-config"
import { aiEnabled, getHomeCards, getSettings } from "@/lib/server-settings"
import "./globals.css"

const inter = Inter({ subsets: ["latin"], variable: "--font-sans" })

export const metadata: Metadata = {
  title: "台股分析",
  description: "台灣股市量化分析系統",
}

export default async function RootLayout({ children }: { children: React.ReactNode }) {
  const [settings, cards, aiStatuses] = [await getSettings(), await getHomeCards(), await getAiStatuses()]
  const { text, ai, cli, provider } = settings
  return (
    <html lang="zh-TW" className={`dark ${inter.variable} ${text === "large" ? "text-large" : ""}`}>
      <body className="flex h-screen bg-background text-foreground antialiased">
        <Sidebar />
        <main className="flex-1 overflow-auto pb-14 md:pb-0"><UpdateNotice />{children}</main>
        {ai !== "off" && <ChatPanel via={ai} cli={cli} ready={ai === "cli" || aiStatuses[provider].ready} />}
        <SettingsDialog initial={settings} initialCards={cards} ai={aiStatuses} aiEnabled={aiEnabled()} />
      </body>
    </html>
  )
}
